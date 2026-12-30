"""Node 5: explain the defect (LLM, structured output, traced)."""

from __future__ import annotations

import re

from ...core.structured import complete_json
from ...schemas.events import (
    AgentEvent,
    EventKind,
    Expression,
    Gesture,
    Highlight,
    Panel,
    Provenance,
)
from ...tools.static_analysis import STYLE_AND_DESIGN_CODES
from ..issues import build_issues
from ..outputs import ExplainOutput
from ..prompts import EXPLAIN_SYSTEM, explain_user
from ..state import MentorState, RunContext

_SCHEMA_LEAK_RE = re.compile(
    r"^(?:(?:is_clean|verdict|focus_lines|severity)\s*[:=]\s*[^,;.\n]+[,;.\s]*)+",
    re.IGNORECASE,
)


_CLEAN_SPEECH_RE = re.compile(
    r"\b(?:code is clean|clean code|looks clean|no (?:bugs|issues|defects) found)\b",
    re.IGNORECASE,
)


def _clean_speech(text: str) -> str:
    cleaned = _SCHEMA_LEAK_RE.sub("", text.strip()).strip()
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned or text.strip()


async def explain_node(state: MentorState, ctx: RunContext) -> list[AgentEvent]:
    clf_summary: str | None = None
    if (
        state.classifier
        and state.classifier.source.endswith("-lora")
        and state.classifier.label != "clean"
        and state.classifier.confidence >= 0.65
    ):
        hint = f" — {state.classifier.hint}" if state.classifier.hint else ""
        clf_summary = (
            f"{state.classifier.source} predicted '{state.classifier.label}' "
            f"({state.classifier.confidence:.0%} confidence){hint}"
        )

    output = await complete_json(
        ctx.llm,
        ExplainOutput,
        EXPLAIN_SYSTEM,
        explain_user(
            state.code,
            state.filename,
            state.diagnostics,
            state.citations,
            classifier_summary=clf_summary,
        ),
        max_tokens=260,
    )
    speech = _clean_speech(output.speech)

    # Normalize verdict against deterministic static diagnostics
    verdict = output.verdict
    if state.diagnostics:
        all_design_only = all(d.code in STYLE_AND_DESIGN_CODES for d in state.diagnostics)
        if all_design_only:
            verdict = "design"
        elif verdict == "clean":
            verdict = "bug"
    elif not output.focus_lines and _CLEAN_SPEECH_RE.search(speech):
        verdict = "clean"

    output = output.model_copy(update={"speech": speech, "verdict": verdict})
    state.explanation = output

    run_id = ctx.tracer.tool_run(
        "llm:explain",
        {
            "provider": ctx.llm.name,
            "diagnostics": len(state.diagnostics),
            "citations": len(state.citations),
        },
        output.model_dump(),
    )
    state.run_ids["explain"] = run_id

    if verdict == "clean" and not state.diagnostics:
        state.halted = True
        return [
            AgentEvent(
                kind=EventKind.speech,
                speech=speech,
                expression=Expression.happy,
                gesture=Gesture.nod,
                provenance=[
                    Provenance(
                        claim_id="clean",
                        tool="llm:explain",
                        run_id=run_id,
                        summary="no defects found",
                    )
                ],
            )
        ]

    max_line = len(state.code.splitlines())
    diag_lines = {d.line for d in state.diagnostics if 1 <= d.line <= max_line}
    llm_lines = {n for n in output.focus_lines if 1 <= n <= max_line}
    lines = sorted(diag_lines | llm_lines)[:6]

    state.issues = build_issues(
        state.code,
        state.diagnostics,
        llm_speech=speech,
        llm_lines=lines,
        llm_verdict=verdict,
    )
    state.active_issue_id = state.issues[0].id if state.issues else None

    is_design = verdict == "design"
    expression = (
        Expression.thinking
        if is_design
        else (Expression.concerned if output.severity == "high" else Expression.thinking)
    )
    gesture = Gesture.point_screen if lines else Gesture.idle
    highlight = (
        Highlight(
            file=state.filename,
            lines=lines,
            kind="warning" if is_design else "error",
            label="design" if is_design else "defect",
        )
        if lines
        else None
    )
    events: list[AgentEvent] = []
    if state.issues:
        events.append(
            AgentEvent(
                kind=EventKind.panel,
                panel=Panel(
                    kind="issues",
                    title="Issues",
                    payload={
                        "issues": [issue.model_dump() for issue in state.issues],
                        "active_id": state.active_issue_id,
                    },
                ),
            )
        )
    events.append(
        AgentEvent(
            kind=EventKind.speech,
            speech=speech,
            expression=expression,
            gesture=gesture,
            highlight=highlight,
            provenance=[
                Provenance(
                    claim_id="design" if is_design else "explanation",
                    tool="llm:explain",
                    run_id=run_id,
                    summary=", ".join(output.concepts) or None,
                )
            ],
        )
    )
    return events
