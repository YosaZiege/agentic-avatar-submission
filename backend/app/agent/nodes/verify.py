"""Node 10: verify the fix against the sandbox evidence and close the loop.

Performs at most one deterministic test-refinement pass if a bug test accidentally
passed on the original buggy code or failed with a test-code collection error.
"""

from __future__ import annotations

from ...core.structured import complete_json
from ...schemas.events import AgentEvent, EventKind, Expression, Gesture, Panel, Provenance
from ...tools.sandbox import SandboxResult
from ..issues import changed_symbols, diagnostics_for_symbol
from ..outputs import TestsOutput
from ..prompts import TESTGEN_SYSTEM, testgen_refine_user
from ..state import MentorState, RunContext
from .fix import _clean_code
from .testgen import (
    _drop_original_tests,
    _ensure_main_imports,
    _ensure_pytest_functions,
    _top_level_symbols,
)


def _provenance(state: MentorState, key: str, claim: str, tool: str) -> Provenance | None:
    run_id = state.run_ids.get(key)
    if run_id is None:
        return None
    return Provenance(claim_id=claim, tool=tool, run_id=run_id)


def inverted_tests(before: SandboxResult, after: SandboxResult) -> list[str]:
    """Return test names that PASSED on original buggy code and FAILED on edited code."""
    before_outcomes = {t.name: t.outcome for t in before.tests}
    return [
        t.name
        for t in after.tests
        if t.outcome == "failed" and before_outcomes.get(t.name) == "passed"
    ]


def is_design_change(state: MentorState, modified: list[str]) -> bool:
    """True when the edited symbol(s) only correspond to design/style issues."""
    if modified and state.issues:
        edited_issues = [i for i in state.issues if i.symbol and i.symbol in modified]
        if edited_issues:
            return all(i.kind == "design" for i in edited_issues)
    return state.explanation is not None and state.explanation.verdict == "design"


def _mark_verified_issues(state: MentorState) -> list[AgentEvent]:
    if not state.issues:
        return []
    modified = changed_symbols(state.code, state.fixed_code) if state.fixed_code else []
    for issue in state.issues:
        if not modified or not issue.symbol or issue.symbol in modified:
            issue.status = "fixed"
    next_open = next((i for i in state.issues if i.status == "open"), None)
    state.active_issue_id = next_open.id if next_open else None
    return [
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="issues",
                title="Issues",
                payload={
                    "issues": [i.model_dump() for i in state.issues],
                    "active_id": state.active_issue_id,
                },
            ),
        )
    ]


async def _refine_tests_once(
    state: MentorState,
    ctx: RunContext,
    feedback: str,
    *,
    untrusted_attempt: bool = False,
) -> list[AgentEvent]:
    """Ask testgen once to strengthen or fix broken tests, then re-run Docker before/after."""
    if not state.fixed_code or not state.tests:
        return []
    explanation = state.explanation.speech if state.explanation else "defect in the submitted code"
    symbols = _top_level_symbols(state.fixed_code)
    modified = changed_symbols(state.code, state.fixed_code)
    scoped_diags = (
        [
            d
            for sym in modified
            for d in diagnostics_for_symbol(state.code, state.diagnostics, sym)
        ]
        if modified
        else state.diagnostics
    )
    try:
        output = await complete_json(
            ctx.llm,
            TestsOutput,
            TESTGEN_SYSTEM,
            testgen_refine_user(
                state.code,
                state.fixed_code,
                explanation,
                state.tests,
                feedback,
                symbols=symbols,
                focus_symbols=modified or None,
                diagnostics=scoped_diags or state.diagnostics,
                untrusted_attempt=untrusted_attempt,
            ),
            temperature=0.4,
            max_tokens=500,
        )
    except Exception:  # noqa: BLE001 - fall back to original verdict if refinement fails
        return []

    refined = _drop_original_tests(
        _ensure_main_imports(
            _ensure_pytest_functions(_clean_code(output.test_code)), state.fixed_code
        )
    )
    if refined.strip() == state.tests.strip():
        return []

    state.tests = refined
    t_run = ctx.tracer.tool_run(
        "llm:testgen", {"provider": ctx.llm.name, "refined": True}, {"test_code": refined}
    )
    state.run_ids["testgen"] = t_run

    before: SandboxResult = await ctx.sandbox.run_tests(state.code, refined)
    b_run = ctx.tracer.tool_run(
        "sandbox:before",
        {"image": getattr(ctx.sandbox, "image", "unknown"), "phase": "before", "refined": True},
        before.model_dump(),
    )
    state.before = before
    state.run_ids["sandbox:before"] = b_run

    after: SandboxResult = await ctx.sandbox.run_tests(state.fixed_code, refined)
    a_run = ctx.tracer.tool_run(
        "sandbox:after",
        {"image": getattr(ctx.sandbox, "image", "unknown"), "phase": "after", "refined": True},
        after.model_dump(),
    )
    state.after = after
    state.run_ids["sandbox:after"] = a_run

    return [
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="test_report",
                title="Refined regression test",
                payload={"phase": "generated", "test_code": refined},
            ),
            provenance=[Provenance(claim_id="tests", tool="llm:testgen", run_id=t_run)],
        ),
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="test_report",
                title="pytest on before code",
                payload={"phase": "before", **before.model_dump()},
            ),
            provenance=[
                Provenance(
                    claim_id="tests-before",
                    tool="sandbox:before",
                    run_id=b_run,
                    summary=before.summary,
                )
            ],
        ),
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="test_report",
                title="pytest on after code",
                payload={"phase": "after", **after.model_dump()},
            ),
            provenance=[
                Provenance(
                    claim_id="tests-after",
                    tool="sandbox:after",
                    run_id=a_run,
                    summary=after.summary,
                )
            ],
        ),
    ]


async def verify_node(state: MentorState, ctx: RunContext) -> list[AgentEvent]:
    before, after = state.before, state.after
    if before is None or after is None:
        return [AgentEvent.error_event("I couldn't verify the fix: the sandbox did not run.")]
    if before.error or after.error:
        message = before.error or after.error
        return [
            AgentEvent.error_event(
                f"I couldn't run the tests: {message}. Build the sandbox image and retry."
            )
        ]

    modified = changed_symbols(state.code, state.fixed_code) if state.fixed_code else []
    is_design = is_design_change(state, modified)
    extra_events: list[AgentEvent] = []

    # Bounded 1-retry test refinement for weak, inverted, or broken tests
    if not is_design and before.ok and after.ok:
        extra_events = await _refine_tests_once(
            state,
            ctx,
            (
                "The previous test PASSED on the original buggy code too! "
                "Strengthen the test inputs to actually trigger the bug on Original code "
                "(e.g. call mutable-default functions twice omitting the default arg, use "
                "consecutive removable items like [-1, -2, 3], and test ALL modified functions)."
            ),
        )
        before, after = state.before, state.after
    elif (
        not is_design
        and not before.timed_out
        and not after.timed_out
        and (inv := inverted_tests(before, after))
    ):
        extra_events = await _refine_tests_once(
            state,
            ctx,
            (
                f"Test(s) {', '.join(inv)} PASSED on Original buggy code and FAILED on Fixed code! "
                "That means your assertion accidentally asserted the BUGGY behavior "
                "(e.g. expecting shared mutable state [1, 2] instead of fresh [2]). "
                "Rewrite test_main.py so EVERY test FAILS on Original code and PASSES on Fixed code."
            ),
        )
        before, after = state.before, state.after
    elif not before.timed_out and not after.timed_out and after.errors > 0 and after.passed == 0:
        err_msg = after.tests[0].message if after.tests and after.tests[0].message else after.stdout_tail
        extra_events = await _refine_tests_once(
            state,
            ctx,
            f"The previous test failed during pytest collection/execution with:\n{err_msg[:500]}",
        )
        before, after = state.before, state.after
    elif not before.timed_out and not after.timed_out and not after.ok and after.failed > 0:
        failed = [t for t in after.tests if t.outcome != "passed"]
        err_msg = (failed[0].message or "") if failed else after.stdout_tail
        extra_events = await _refine_tests_once(
            state,
            ctx,
            (
                f"The previous test FAILED against Fixed code with:\n{err_msg[:500]}\n"
                "Check your test's expected values, argument order, and edge cases against "
                "Fixed code, and rewrite test_main.py so EVERY test FAILS on Original code "
                "and PASSES on Fixed code."
            ),
        )
        before, after = state.before, state.after

    assert before is not None and after is not None
    provenance = [
        p
        for p in (
            _provenance(state, "sandbox:before", "tests-before", "sandbox:before"),
            _provenance(state, "sandbox:after", "tests-after", "sandbox:after"),
        )
        if p is not None
    ]

    if before.timed_out and after.ok:
        return [
            *extra_events,
            *_mark_verified_issues(state),
            AgentEvent(
                kind=EventKind.speech,
                speech=(
                    f"Verified. Original timed out (infinite loop), "
                    f"and the fix passes ({after.summary})."
                ),
                expression=Expression.happy,
                gesture=Gesture.nod,
                provenance=provenance,
            ),
        ]
    if before.timed_out or after.timed_out:
        return [
            *extra_events,
            AgentEvent(
                kind=EventKind.speech,
                speech="The tests timed out - probably an infinite loop. I need to inspect that before trusting the fix.",
                expression=Expression.concerned,
                provenance=provenance,
            ),
        ]
    if before.ok and after.ok:
        if is_design:
            return [
                *extra_events,
                *_mark_verified_issues(state),
                AgentEvent(
                    kind=EventKind.speech,
                    speech=(
                        f"Refactor verified. Both original and refactored code pass ({after.summary}), "
                        "preserving behavior cleanly."
                    ),
                    expression=Expression.happy,
                    gesture=Gesture.nod,
                    provenance=provenance,
                ),
            ]
        return [
            *extra_events,
            AgentEvent(
                kind=EventKind.speech,
                speech=(
                    "Careful: the test passes on the original code too, so it does not capture the bug. "
                    "I'll refine it."
                ),
                expression=Expression.confused,
                gesture=Gesture.shrug,
                provenance=provenance,
            ),
        ]
    if after.ok:
        return [
            *extra_events,
            *_mark_verified_issues(state),
            AgentEvent(
                kind=EventKind.speech,
                speech=(
                    f"Verified. Original failed ({before.summary}), "
                    f"and the fix passes ({after.summary})."
                ),
                expression=Expression.happy,
                gesture=Gesture.nod,
                provenance=provenance,
            ),
        ]
    if after.exit_code == 5 or (
        after.passed == 0 and after.failed == 0 and after.errors == 0
    ):
        return [
            *extra_events,
            AgentEvent(
                kind=EventKind.speech,
                speech="Pytest collected no tests — try regenerating or inspect test_main.py.",
                expression=Expression.confused,
                gesture=Gesture.shrug,
                provenance=provenance,
            ),
        ]
    if after.passed > 0 and (after.failed > 0 or after.errors > 0):
        return [
            *extra_events,
            AgentEvent(
                kind=EventKind.speech,
                speech=(
                    f"Partial progress: {after.passed} test passed, "
                    f"{after.failed + after.errors} still failing. Check the report for what's left."
                ),
                expression=Expression.thinking,
                gesture=Gesture.point_screen,
                provenance=provenance,
            ),
        ]
    return [
        *extra_events,
        AgentEvent(
            kind=EventKind.speech,
            speech=f"The fix doesn't pass yet: {after.summary}. Let's iterate on the correction.",
            expression=Expression.concerned,
            provenance=provenance,
        ),
    ]
