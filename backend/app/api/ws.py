"""WebSocket endpoint: streams AgentEvents for per-issue guided/auto review and Q&A."""

from __future__ import annotations

import asyncio
import difflib
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..agent.graph import DIAGNOSE_NODES, FIX_NODES, VERIFY_NODES, MentorGraph
from ..agent.issues import (
    DetectedIssue,
    changed_symbols,
    diagnostics_for_symbol,
    refresh_issue_lines,
)
from ..agent.nodes import fix_node, run_after_node, run_before_node, testgen_node
from ..agent.nodes.verify import _refine_tests_once, inverted_tests, is_design_change
from ..agent.outputs import ChatOutput, EditFeedbackOutput, HintOutput
from ..agent.prompts import (
    CHAT_SYSTEM,
    EDIT_FEEDBACK_SYSTEM,
    HINT_SYSTEM,
    chat_user,
    edit_feedback_user,
    hint_user,
)
from ..agent.state import MentorState
from ..core.structured import complete_json
from ..schemas.events import (
    AgentEvent,
    EventKind,
    Expression,
    Gesture,
    Highlight,
    Panel,
    Provenance,
)
from ..tools.static_analysis import analyze, syntax_error
from .deps import make_context

log = logging.getLogger(__name__)
router = APIRouter()


def _active_issue(state: MentorState, issue_id: str | None = None) -> DetectedIssue | None:
    if issue_id:
        match = next((i for i in state.issues if i.id == issue_id), None)
        if match is not None:
            state.active_issue_id = match.id
            return match
    if state.active_issue_id:
        match = next(
            (i for i in state.issues if i.id == state.active_issue_id and i.status == "open"),
            None,
        )
        if match is not None:
            return match
    first_open = next((i for i in state.issues if i.status == "open"), None)
    state.active_issue_id = first_open.id if first_open else None
    return first_open


def _issues_panel(state: MentorState, *, synced_code: str | None = None) -> AgentEvent:
    payload: dict[str, object] = {
        "issues": [i.model_dump() for i in state.issues],
        "active_id": state.active_issue_id,
    }
    if synced_code is not None:
        payload["synced_code"] = synced_code
    return AgentEvent(
        kind=EventKind.panel,
        panel=Panel(kind="issues", title="Issues", payload=payload),
    )


def _issue_prompt_text(issue: DetectedIssue | None) -> str | None:
    if issue is None:
        return None
    line_str = ", ".join(str(n) for n in issue.lines) if issue.lines else "unknown"
    sym_str = f" in {issue.symbol}" if issue.symbol else ""
    return f"Issue ({issue.kind}) on line(s) {line_str}{sym_str}: {issue.summary}"


@router.websocket("/ws/{session_id}")
async def mentor_socket(websocket: WebSocket, session_id: str) -> None:
    await websocket.accept()
    ctx = make_context(websocket, session_id)
    graph = MentorGraph(ctx)
    history: list[dict[str, str]] = []

    async def emit(event: AgentEvent) -> None:
        if event.kind == EventKind.speech and event.speech:
            history.append({"role": "mentor", "text": event.speech})
        await websocket.send_json(event.model_dump(mode="json"))

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"kind": "error", "error": "invalid JSON"})
                continue
            if not isinstance(message, dict):
                await websocket.send_json({"kind": "error", "error": "expected JSON object"})
                continue

            kind = message.get("type")
            if kind == "ping":
                await websocket.send_json({"kind": "status", "status": "pong"})

            elif kind == "analyze":
                code = message.get("code", "")
                filename = message.get("filename", "main.py")
                mode = message.get("mode", "guided")
                if not isinstance(code, str) or not code.strip():
                    await websocket.send_json({"kind": "error", "error": "empty code"})
                    continue
                history.append({"role": "student", "text": f"Submitted {filename} for review."})
                if mode == "auto":
                    async for event in graph.stream(code, filename):
                        await emit(event)
                else:
                    state = MentorState(code=code, filename=filename)
                    async for event in graph.run_nodes(
                        state, DIAGNOSE_NODES, final_status="awaiting:fix"
                    ):
                        await emit(event)

            elif kind == "step":
                action = message.get("action")
                code = message.get("code", "")
                filename = message.get("filename", "main.py")
                issue_id = message.get("issue_id")
                state = graph.last_state
                if state is None:
                    if not isinstance(code, str) or not code.strip():
                        await websocket.send_json({"kind": "error", "error": "analyze code first"})
                        continue
                    state = MentorState(code=code, filename=filename)
                    graph.last_state = state

                if action == "focus_issue":
                    issue = _active_issue(
                        state, issue_id if isinstance(issue_id, str) else None
                    )
                    if issue is not None:
                        await emit(_issues_panel(state))
                        if issue.lines:
                            await emit(
                                AgentEvent(
                                    kind=EventKind.highlight,
                                    highlight=Highlight(
                                        file=state.filename,
                                        lines=issue.lines,
                                        kind="warning" if issue.kind == "design" else "error",
                                        label=issue.symbol or issue.kind,
                                    ),
                                )
                            )
                    await emit(AgentEvent.status_event("done"))

                elif action == "hint":
                    await emit(AgentEvent.status_event("running:hint"))
                    issue = _active_issue(
                        state, issue_id if isinstance(issue_id, str) else None
                    )
                    explanation = state.explanation.speech if state.explanation else ""
                    scoped_diags = (
                        diagnostics_for_symbol(state.code, state.diagnostics, issue.symbol)
                        if issue and issue.symbol
                        else state.diagnostics
                    )
                    try:
                        out = await complete_json(
                            ctx.llm,
                            HintOutput,
                            HINT_SYSTEM,
                            hint_user(
                                state.code,
                                state.filename,
                                scoped_diags or state.diagnostics,
                                explanation,
                                focus_issue=_issue_prompt_text(issue),
                            ),
                            max_tokens=160,
                        )
                    except Exception as exc:  # noqa: BLE001
                        await emit(AgentEvent.error_event(f"hint: {exc}"))
                        await emit(AgentEvent.status_event("done"))
                        continue
                    run_id = ctx.tracer.tool_run(
                        "llm:hint",
                        {"provider": ctx.llm.name, "issue_id": issue.id if issue else None},
                        out.model_dump(),
                    )
                    max_line = len(state.code.splitlines())
                    hl = sorted({n for n in out.highlight_lines if 1 <= n <= max_line})[:5]
                    if not hl:
                        fallback = list(issue.lines) if issue else [d.line for d in state.diagnostics]
                        if not fallback and state.explanation:
                            fallback = list(state.explanation.focus_lines)
                        hl = sorted({n for n in fallback if 1 <= n <= max_line})[:5]
                    hint_event = AgentEvent(
                        kind=EventKind.speech,
                        speech=out.speech,
                        expression=Expression.thinking,
                        gesture=Gesture.point_screen if hl else Gesture.idle,
                        highlight=(
                            Highlight(file=state.filename, lines=hl, kind="warning", label="hint")
                            if hl
                            else None
                        ),
                        provenance=[Provenance(claim_id="hint", tool="llm:hint", run_id=run_id)],
                    )
                    ctx.tracer.event(hint_event)
                    await emit(hint_event)
                    await emit(AgentEvent.status_event("awaiting:fix"))
                    await emit(AgentEvent.status_event("done"))

                elif action == "fix":
                    issue = _active_issue(
                        state, issue_id if isinstance(issue_id, str) else None
                    )
                    if len(state.issues) > 1 and issue is not None and issue.status == "open":
                        focus_text = _issue_prompt_text(issue)
                        focus_sym = issue.symbol

                        async def _fix_single(
                            st: MentorState,
                            c,
                            _focus: str | None = focus_text,
                            _sym: str | None = focus_sym,
                        ) -> list[AgentEvent]:
                            return await fix_node(
                                st, c, focus_issue=_focus, focus_symbol=_sym
                            )

                        _fix_single.__name__ = "fix_node"
                        async for event in graph.run_nodes(
                            state, [_fix_single], emit_started=False, final_status="awaiting:verify"
                        ):
                            await emit(event)
                    else:
                        async for event in graph.run_nodes(
                            state, FIX_NODES, emit_started=False, final_status="awaiting:verify"
                        ):
                            await emit(event)

                elif action == "verify":
                    nodes = (
                        FIX_NODES + VERIFY_NODES if state.fixed_code is None else VERIFY_NODES
                    )
                    # Snapshot open issues before verify_node marks all fixed on auto runs
                    open_before = [i.id for i in state.issues if i.status == "open"]
                    modified = (
                        changed_symbols(state.code, state.fixed_code)
                        if state.fixed_code
                        else []
                    )
                    design_verify = is_design_change(state, modified)
                    async for event in graph.run_nodes(state, nodes, emit_started=False):
                        proof_ok = bool(
                            state.after
                            and state.after.ok
                            and (design_verify or state.before is None or not state.before.ok)
                        )
                        if (
                            event.kind == EventKind.status
                            and event.status == "done"
                            and proof_ok
                            and state.fixed_code
                        ):
                            new_diags = await asyncio.to_thread(analyze, state.fixed_code)
                            # Keep any still-unfixed issues open when fixing one issue at a time
                            still_open: list[DetectedIssue] = []
                            for issue in state.issues:
                                if issue.id not in open_before:
                                    issue.status = "fixed"
                                    continue
                                if issue.symbol and modified and issue.symbol not in modified:
                                    rem = diagnostics_for_symbol(
                                        state.fixed_code, new_diags, issue.symbol
                                    )
                                    if rem or len(open_before) > 1:
                                        issue.status = "open"
                                        still_open.append(issue)
                                        continue
                                issue.status = "fixed"
                            if still_open:
                                state.code = state.fixed_code
                                state.diagnostics = new_diags
                                state.fixed_code = None
                                state.tests = None
                                refresh_issue_lines(state.issues, state.code, new_diags)
                                next_issue = still_open[0]
                                state.active_issue_id = next_issue.id
                                await emit(_issues_panel(state, synced_code=state.code))
                                next_line = (
                                    f"line {next_issue.lines[0]}"
                                    if next_issue.lines
                                    else "the next issue"
                                )
                                await emit(
                                    AgentEvent(
                                        kind=EventKind.speech,
                                        speech=(
                                            f"Next up ({len(still_open)} left): "
                                            f"check {next_line} in {next_issue.symbol or 'main.py'}."
                                        ),
                                        expression=Expression.thinking,
                                        gesture=Gesture.point_screen,
                                        highlight=(
                                            Highlight(
                                                file=state.filename,
                                                lines=next_issue.lines,
                                                kind="error",
                                                label=next_issue.symbol or "next",
                                            )
                                            if next_issue.lines
                                            else None
                                        ),
                                    )
                                )
                                await emit(AgentEvent.status_event("awaiting:fix"))
                        await emit(event)

                elif action == "finish":
                    remaining = VERIFY_NODES if state.fixed_code else FIX_NODES + VERIFY_NODES
                    async for event in graph.run_nodes(state, remaining, emit_started=False):
                        await emit(event)

                elif action == "check_user_fix":
                    if not isinstance(code, str) or not code.strip():
                        await emit(AgentEvent.error_event("Editor is empty."))
                        await emit(AgentEvent.status_event("done"))
                        continue
                    err = syntax_error(code)
                    if err is not None:
                        await emit(
                            AgentEvent(
                                kind=EventKind.speech,
                                speech=f"Syntax error on line {err.line}: {err.message}. Fix that first.",
                                expression=Expression.concerned,
                                highlight=Highlight(
                                    file=state.filename,
                                    lines=[err.line],
                                    kind="error",
                                    label=err.code,
                                ),
                            )
                        )
                        await emit(AgentEvent.status_event("awaiting:fix"))
                        await emit(AgentEvent.status_event("done"))
                        continue
                    if code.strip() == state.code.strip():
                        await emit(
                            AgentEvent.say(
                                "Edit main.py first, then click Check my edit so I can test your changes.",
                                expression=Expression.thinking,
                                gesture=Gesture.point_screen,
                            )
                        )
                        await emit(AgentEvent.status_event("awaiting:fix"))
                        await emit(AgentEvent.status_event("done"))
                        continue

                    # Step 1: Re-run deterministic static analysis on the student's edited code
                    await emit(AgentEvent.status_event("running:analyze"))
                    new_diags = await asyncio.to_thread(analyze, code)
                    modified = changed_symbols(state.code, code)
                    active = _active_issue(
                        state, issue_id if isinstance(issue_id, str) else None
                    )

                    await emit(
                        AgentEvent(
                            kind=EventKind.panel,
                            panel=Panel(
                                kind="diagnostics",
                                title="Static analysis (your edit)",
                                payload={
                                    "diagnostics": [d.model_dump() for d in new_diags],
                                    "summary": f"{len(new_diags)} finding(s)",
                                },
                            ),
                        )
                    )

                    # Check if any function the student edited STILL triggers static diagnostics
                    remaining_on_edited = (
                        [
                            d
                            for sym in modified
                            for d in diagnostics_for_symbol(code, new_diags, sym)
                        ]
                        if modified
                        else new_diags
                    )

                    if remaining_on_edited:
                        refresh_issue_lines(state.issues, code, new_diags)
                        if state.issues:
                            await emit(_issues_panel(state))
                        try:
                            fb = await complete_json(
                                ctx.llm,
                                EditFeedbackOutput,
                                EDIT_FEEDBACK_SYSTEM,
                                edit_feedback_user(
                                    state.code,
                                    code,
                                    state.filename,
                                    remaining_diagnostics=remaining_on_edited,
                                    focus_issue=_issue_prompt_text(active),
                                ),
                                max_tokens=160,
                            )
                            speech_text = fb.speech
                            hl_lines = fb.highlight_lines or [remaining_on_edited[0].line]
                        except Exception:  # noqa: BLE001
                            first = remaining_on_edited[0]
                            speech_text = (
                                f"Close, but line {first.line} still flags: {first.message}."
                            )
                            hl_lines = [first.line]

                        max_line = len(code.splitlines())
                        hl_lines = sorted({n for n in hl_lines if 1 <= n <= max_line})[:5]
                        run_id = ctx.tracer.tool_run(
                            "ruff:user_edit",
                            {"modified": modified},
                            {"remaining": [d.model_dump() for d in remaining_on_edited]},
                        )
                        await emit(
                            AgentEvent(
                                kind=EventKind.speech,
                                speech=speech_text,
                                expression=Expression.thinking,
                                gesture=Gesture.point_screen,
                                highlight=(
                                    Highlight(
                                        file=state.filename,
                                        lines=hl_lines,
                                        kind="warning",
                                        label="almost there",
                                    )
                                    if hl_lines
                                    else None
                                ),
                                provenance=[
                                    Provenance(
                                        claim_id="hint",
                                        tool="llm:hint",
                                        run_id=run_id,
                                        summary="static check on edit",
                                    )
                                ],
                            )
                        )
                        await emit(AgentEvent.status_event("awaiting:fix"))
                        await emit(AgentEvent.status_event("done"))
                        continue

                    # Step 2: Static check on edited symbols is clean — prove their edit in Docker!
                    original_baseline = state.code
                    state.fixed_code = code
                    state.tests = None  # regenerate tests focused on the student's modified symbols
                    unified = "\n".join(
                        difflib.unified_diff(
                            original_baseline.splitlines(),
                            code.splitlines(),
                            fromfile=f"{state.filename} (before)",
                            tofile=f"{state.filename} (your fix)",
                            lineterm="",
                        )
                    )
                    await emit(
                        AgentEvent(
                            kind=EventKind.panel,
                            panel=Panel(
                                kind="diff",
                                title="Your edit",
                                payload={
                                    "unified": unified,
                                    "before": original_baseline,
                                    "after": code,
                                },
                            ),
                        )
                    )

                    # Run testgen (without trusting student code as ground truth!) + before + after
                    async def _testgen_user_check(st: MentorState, c) -> list[AgentEvent]:
                        return await testgen_node(st, c, untrusted_attempt=True)

                    _testgen_user_check.__name__ = "testgen_node"

                    async for event in graph.run_nodes(
                        state,
                        [_testgen_user_check, run_before_node, run_after_node],
                        emit_started=False,
                        final_status="done",
                    ):
                        if event.kind == EventKind.status and event.status == "done":
                            break
                        await emit(event)

                    before, after = state.before, state.after
                    is_design = is_design_change(state, modified)
                    # Refine weak, inverted, or broken tests once (never trusting student code!)
                    if not is_design and before and after and before.ok and after.ok:
                        refined_events = await _refine_tests_once(
                            state,
                            ctx,
                            (
                                "The previous test PASSED on the original buggy code too! "
                                "Use stronger inputs so EVERY test FAILS on Original buggy code "
                                "(e.g. call mutable-default functions twice omitting the default, "
                                "use consecutive removable items, and test every modified function)."
                            ),
                            untrusted_attempt=True,
                        )
                        for ev in refined_events:
                            await emit(ev)
                        before, after = state.before, state.after
                    elif (
                        not is_design
                        and before
                        and after
                        and not before.timed_out
                        and not after.timed_out
                        and (inv := inverted_tests(before, after))
                    ):
                        refined_events = await _refine_tests_once(
                            state,
                            ctx,
                            (
                                f"Test(s) {', '.join(inv)} PASSED on Original buggy code! "
                                "That means the assertion either did not trigger the bug or "
                                "accidentally asserted the BUGGY behavior (for mutable defaults, "
                                "calling twice omitting the default must return [1] then [2], "
                                "NEVER [1, 2]). Rewrite test_main.py so EVERY test FAILS on "
                                "Original buggy code and asserts ONLY the true fixed specification."
                            ),
                            untrusted_attempt=True,
                        )
                        for ev in refined_events:
                            await emit(ev)
                        before, after = state.before, state.after
                    elif (
                        before
                        and after
                        and not before.timed_out
                        and not after.timed_out
                        and after.errors > 0
                        and after.passed == 0
                    ):
                        err_msg = (
                            after.tests[0].message
                            if after.tests and after.tests[0].message
                            else after.stdout_tail
                        )
                        refined_events = await _refine_tests_once(
                            state,
                            ctx,
                            f"The previous test crashed during pytest collection:\n{err_msg[:500]}",
                            untrusted_attempt=True,
                        )
                        for ev in refined_events:
                            await emit(ev)
                        before, after = state.before, state.after

                    provenance = [
                        Provenance(claim_id=c, tool=t, run_id=state.run_ids[t])
                        for c, t in (
                            ("tests-before", "sandbox:before"),
                            ("tests-after", "sandbox:after"),
                        )
                        if t in state.run_ids
                    ]

                    proof_valid = bool(
                        after
                        and after.ok
                        and (is_design or before is None or not before.ok)
                    )
                    if proof_valid and after:
                        # Mark edited issues resolved!
                        for issue in state.issues:
                            if issue.status == "fixed":
                                continue
                            if not modified or not issue.symbol or issue.symbol in modified:
                                issue.status = "fixed"
                        state.code = code
                        state.diagnostics = new_diags
                        state.fixed_code = None
                        state.tests = None
                        refresh_issue_lines(state.issues, code, new_diags)

                        remaining_open = [i for i in state.issues if i.status == "open"]
                        if remaining_open:
                            next_issue = remaining_open[0]
                            state.active_issue_id = next_issue.id
                            await emit(_issues_panel(state))
                            fixed_label = ", ".join(modified) if modified else "that issue"
                            next_line = (
                                f"line {next_issue.lines[0]}" if next_issue.lines else "the next spot"
                            )
                            await emit(
                                AgentEvent(
                                    kind=EventKind.speech,
                                    speech=(
                                        f"Verified! Your fix for {fixed_label} passed ({after.summary}). "
                                        f"Next issue ({len(remaining_open)} left): {next_line} in "
                                        f"{next_issue.symbol or 'main.py'}."
                                    ),
                                    expression=Expression.happy,
                                    gesture=Gesture.nod,
                                    highlight=(
                                        Highlight(
                                            file=state.filename,
                                            lines=next_issue.lines,
                                            kind="error",
                                            label=next_issue.symbol or "next",
                                        )
                                        if next_issue.lines
                                        else None
                                    ),
                                    provenance=provenance,
                                )
                            )
                            await emit(AgentEvent.status_event("awaiting:fix"))
                            await emit(AgentEvent.status_event("done"))
                        else:
                            for issue in state.issues:
                                issue.status = "fixed"
                            state.active_issue_id = None
                            if state.issues:
                                await emit(_issues_panel(state))
                            before_msg = (
                                f"Original failed ({before.summary}), and "
                                if before and not before.ok
                                else ""
                            )
                            await emit(
                                AgentEvent(
                                    kind=EventKind.speech,
                                    speech=(
                                        f"Verified. {before_msg}your fix passes ({after.summary}) "
                                        "with no remaining issues!"
                                    ),
                                    expression=Expression.happy,
                                    gesture=Gesture.nod,
                                    provenance=provenance,
                                )
                            )
                            await emit(AgentEvent.status_event("done"))
                    elif before and before.ok and after and after.ok:
                        state.fixed_code = None
                        state.tests = None
                        await emit(
                            AgentEvent(
                                kind=EventKind.speech,
                                speech=(
                                    "Your edit passed, but that test passed on the original code too "
                                    "so it didn't prove the fix yet."
                                ),
                                expression=Expression.confused,
                                gesture=Gesture.shrug,
                                provenance=provenance,
                            )
                        )
                        await emit(AgentEvent.status_event("awaiting:fix"))
                        await emit(AgentEvent.status_event("done"))
                    else:
                        state.fixed_code = None
                        state.tests = None
                        # Give targeted coaching based on the actual pytest failure
                        fail_msg = ""
                        if after:
                            failed_tests = [t for t in after.tests if t.outcome != "passed"]
                            fail_msg = (
                                (failed_tests[0].message or "")
                                if failed_tests
                                else after.stdout_tail
                            )
                        try:
                            fb = await complete_json(
                                ctx.llm,
                                EditFeedbackOutput,
                                EDIT_FEEDBACK_SYSTEM,
                                edit_feedback_user(
                                    original_baseline,
                                    code,
                                    state.filename,
                                    pytest_failure=fail_msg or (after.summary if after else "failed"),
                                    focus_issue=_issue_prompt_text(active) if len(modified) <= 1 else None,
                                ),
                                max_tokens=160,
                            )
                            speech_text = fb.speech
                            hl_lines = fb.highlight_lines
                        except Exception:  # noqa: BLE001
                            speech_text = (
                                f"Your edit doesn't pass yet ({after.summary if after else 'error'}). "
                                "Check the sandbox report and try again."
                            )
                            hl_lines = active.lines if active else []

                        max_line = len(code.splitlines())
                        hl_lines = sorted({n for n in hl_lines if 1 <= n <= max_line})[:5]
                        await emit(
                            AgentEvent(
                                kind=EventKind.speech,
                                speech=speech_text,
                                expression=Expression.concerned,
                                gesture=Gesture.point_screen if hl_lines else Gesture.idle,
                                highlight=(
                                    Highlight(
                                        file=state.filename,
                                        lines=hl_lines,
                                        kind="error",
                                        label="still failing",
                                    )
                                    if hl_lines
                                    else None
                                ),
                                provenance=provenance,
                            )
                        )
                        await emit(AgentEvent.status_event("awaiting:fix"))
                        await emit(AgentEvent.status_event("done"))
                else:
                    await websocket.send_json({"kind": "error", "error": f"unknown step: {action}"})

            elif kind == "chat":
                question = message.get("message", "")
                code = message.get("code", "")
                filename = message.get("filename", "main.py")
                raw_selected = message.get("selected_lines") or []
                if not isinstance(question, str) or not question.strip():
                    await websocket.send_json({"kind": "error", "error": "empty message"})
                    continue
                selected_lines = [
                    int(n) for n in raw_selected if isinstance(n, int) and n >= 1
                ][:20]

                await emit(AgentEvent.status_event("chatting"))
                last = graph.last_state
                chat_citations = await asyncio.to_thread(ctx.kb.query, question.strip(), 3)
                rag_provenance: list[Provenance] = []
                if chat_citations:
                    rag_run_id = ctx.tracer.tool_run(
                        "rag:retrieve",
                        {"query": question.strip()[:200], "k": 3},
                        {"citations": [c.model_dump() for c in chat_citations]},
                    )
                    rag_provenance.append(
                        Provenance(
                            claim_id="citations",
                            tool="rag:retrieve",
                            run_id=rag_run_id,
                            summary=f"{len(chat_citations)} doc excerpt(s)",
                        )
                    )
                prompt = chat_user(
                    question.strip(),
                    code if isinstance(code, str) else "",
                    filename if isinstance(filename, str) else "main.py",
                    selected_lines=selected_lines,
                    diagnostics=last.diagnostics if last else None,
                    citations=chat_citations or None,
                    fixed_code=last.fixed_code if last else None,
                    before_summary=last.before.summary if last and last.before else None,
                    after_summary=last.after.summary if last and last.after else None,
                    history=history,
                )
                try:
                    output = await complete_json(
                        ctx.llm, ChatOutput, CHAT_SYSTEM, prompt, max_tokens=220
                    )
                except Exception as exc:  # noqa: BLE001
                    await emit(AgentEvent.error_event(f"chat: {exc}"))
                    await emit(AgentEvent.status_event("done"))
                    continue

                run_id = ctx.tracer.tool_run(
                    "llm:chat",
                    {"provider": ctx.llm.name, "selected_lines": selected_lines},
                    output.model_dump(),
                )
                max_line = len((code if isinstance(code, str) else "").splitlines())
                hl_lines = sorted(
                    {n for n in output.highlight_lines if 1 <= n <= max_line}
                )[:8]
                if not hl_lines and selected_lines:
                    hl_lines = sorted({n for n in selected_lines if 1 <= n <= max_line})[:8]

                highlight = (
                    Highlight(
                        file=filename if isinstance(filename, str) else "main.py",
                        lines=hl_lines,
                        kind="info",
                        label="referenced",
                    )
                    if hl_lines
                    else None
                )
                reply = AgentEvent(
                    kind=EventKind.speech,
                    speech=output.speech,
                    expression=Expression(output.expression),
                    gesture=Gesture.point_screen if hl_lines else Gesture(output.gesture),
                    highlight=highlight,
                    citations=chat_citations,
                    provenance=[
                        Provenance(claim_id="chat", tool="llm:chat", run_id=run_id),
                        *rag_provenance,
                    ],
                )
                ctx.tracer.event(reply)
                history.append({"role": "student", "text": question.strip()})
                await emit(reply)
                await emit(AgentEvent.status_event("done"))
            else:
                await websocket.send_json({"kind": "error", "error": f"unknown type: {kind}"})
    except WebSocketDisconnect:
        log.info("session %s disconnected", session_id)
