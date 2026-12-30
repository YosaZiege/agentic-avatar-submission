"""Node 3: defect classification.

Currently uses the heuristic classifier; the ML track plugs in the fine-tuned
CodeBERT adapter behind the same `Classifier` protocol.
"""

from __future__ import annotations

import asyncio

from ...schemas.events import AgentEvent, EventKind, Expression, Panel, Provenance
from ..state import MentorState, RunContext


async def classify_node(state: MentorState, ctx: RunContext) -> list[AgentEvent]:
    result = await asyncio.to_thread(ctx.classifier.classify, state.code, state.diagnostics)
    state.classifier = result
    run_id = ctx.tracer.tool_run(
        "classifier",
        {"source": result.source, "filename": state.filename},
        result.model_dump(),
    )
    state.run_ids["classifier"] = run_id
    return [
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="classifier",
                title="Defect classifier",
                payload=result.model_dump(),
            ),
            expression=Expression.thinking,
            provenance=[
                Provenance(
                    claim_id="classification",
                    tool="classifier",
                    run_id=run_id,
                    summary=f"{result.label} ({result.confidence:.0%})",
                )
            ],
        )
    ]
