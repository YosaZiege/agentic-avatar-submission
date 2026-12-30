"""Node 6: propose a minimal fix and show the diff."""

from __future__ import annotations

import ast
import difflib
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
from ..issues import diagnostics_for_symbol, splice_single_symbol
from ..outputs import FixOutput
from ..prompts import FIX_SYSTEM, fix_user
from ..state import MentorState, RunContext

_LINE_PREFIX_RE = re.compile(r"^\s*\d+\s*\|\s?")


def _clean_code(raw: str) -> str:
    text = raw.strip("\n")
    if text.lstrip().startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines)
    # Recover if a local model double-escaped newlines inside a JSON string
    if "\\n" in text:
        try:
            ast.parse(text)
        except SyntaxError:
            unescaped = text.replace("\\n", "\n").replace("\\t", "\t")
            try:
                ast.parse(unescaped)
                text = unescaped
            except SyntaxError:
                pass
    lines = text.splitlines()
    non_empty = [line for line in lines if line.strip()]
    if non_empty and sum(bool(_LINE_PREFIX_RE.match(line)) for line in non_empty) >= len(non_empty) / 2:
        lines = [_LINE_PREFIX_RE.sub("", line, count=1) for line in lines]
    return "\n".join(lines) + ("\n" if lines else "")


async def fix_node(
    state: MentorState,
    ctx: RunContext,
    *,
    focus_issue: str | None = None,
    focus_symbol: str | None = None,
) -> list[AgentEvent]:
    explanation = state.explanation.speech if state.explanation else None
    scoped_diags = (
        diagnostics_for_symbol(state.code, state.diagnostics, focus_symbol)
        if focus_symbol
        else state.diagnostics
    )
    output = await complete_json(
        ctx.llm,
        FixOutput,
        FIX_SYSTEM,
        fix_user(
            state.code,
            state.filename,
            scoped_diags,
            explanation,
            focus_issue=focus_issue,
        ),
        max_tokens=800,
    )
    fixed_code = _clean_code(output.fixed_code)
    if focus_symbol:
        fixed_code = splice_single_symbol(state.code, fixed_code, focus_symbol)
    state.fixed_code = fixed_code
    unified = "\n".join(
        difflib.unified_diff(
            state.code.splitlines(),
            fixed_code.splitlines(),
            fromfile=f"{state.filename} (before)",
            tofile=f"{state.filename} (after)",
            lineterm="",
        )
    )
    max_line = len(state.code.splitlines())
    lines: list[int] = []
    if unified.strip():
        old_lines = state.code.splitlines()
        new_lines = fixed_code.splitlines()
        matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
        inferred = {
            line_no
            for tag, i1, i2, _, _ in matcher.get_opcodes()
            if tag != "equal"
            for line_no in range(i1 + 1, max(i1 + 1, i2) + 1)
            if 1 <= line_no <= max_line
        }
        lines = sorted(inferred)[:6]

    run_id = ctx.tracer.tool_run(
        "llm:fix",
        {"provider": ctx.llm.name},
        {"rationale": output.rationale, "lines_changed": lines},
    )
    state.run_ids["fix"] = run_id

    if not unified.strip() and not state.diagnostics:
        state.halted = True
        return [
            AgentEvent(
                kind=EventKind.speech,
                speech="Looks good already — no changes needed.",
                expression=Expression.happy,
                gesture=Gesture.nod,
                provenance=[
                    Provenance(
                        claim_id="clean",
                        tool="llm:fix",
                        run_id=run_id,
                        summary="no changes needed",
                    )
                ],
            )
        ]

    speech = output.speech.strip()
    if unified.strip() and speech.lower().startswith("no changes"):
        speech = output.rationale.strip() or "Applied the proposed fix."
    highlight = (
        Highlight(file=state.filename, lines=lines, kind="fix", label="changed")
        if lines
        else None
    )
    events = [
        AgentEvent(
            kind=EventKind.speech,
            speech=speech,
            expression=Expression.neutral,
            gesture=Gesture.point_screen,
            highlight=highlight,
            provenance=[
                Provenance(claim_id="fix", tool="llm:fix", run_id=run_id, summary=output.rationale)
            ],
        ),
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="diff",
                title="Proposed fix",
                payload={"unified": unified, "before": state.code, "after": fixed_code},
            ),
        ),
    ]
    return events
