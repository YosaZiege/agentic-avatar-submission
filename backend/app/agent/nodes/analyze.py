"""Node 2: static analysis (ruff), normalized and traced."""

from __future__ import annotations

import asyncio

from ...schemas.events import AgentEvent, EventKind, Highlight, Panel, Provenance
from ...tools.static_analysis import analyze
from ..state import MentorState, RunContext


async def analyze_node(state: MentorState, ctx: RunContext) -> list[AgentEvent]:
    diagnostics = await asyncio.to_thread(analyze, state.code)
    state.diagnostics = diagnostics

    run_id = ctx.tracer.tool_run(
        "ruff",
        {"filename": state.filename, "line_count": len(state.code.splitlines())},
        {"diagnostics": [d.model_dump() for d in diagnostics]},
    )
    state.run_ids["ruff"] = run_id

    lines = sorted({d.line for d in diagnostics})[:4]
    events = [
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="diagnostics",
                title="Static analysis",
                payload={
                    "diagnostics": [d.model_dump() for d in diagnostics],
                    "summary": f"{len(diagnostics)} finding(s)",
                },
            ),
            provenance=[
                Provenance(
                    claim_id="static-analysis",
                    tool="ruff",
                    run_id=run_id,
                    summary=f"{len(diagnostics)} diagnostics",
                )
            ],
        )
    ]
    if lines:
        events.append(
            AgentEvent(
                kind=EventKind.highlight,
                highlight=Highlight(
                    file=state.filename, lines=lines, kind="warning", label=diagnostics[0].code
                ),
            )
        )
    return events
