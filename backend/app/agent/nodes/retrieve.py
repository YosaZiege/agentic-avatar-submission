"""Node 4: retrieve documentation excerpts for the observed diagnostics and code."""

from __future__ import annotations

import asyncio

from ...schemas.events import AgentEvent, EventKind, Provenance
from ..state import MentorState, RunContext


async def retrieve_node(state: MentorState, ctx: RunContext) -> list[AgentEvent]:
    query_parts = [d.message for d in state.diagnostics]
    if state.classifier and state.classifier.hint:
        query_parts.append(state.classifier.hint)
    query_parts += [span.name for span in state.spans]
    if not query_parts:
        query_parts.append(state.code[:240])
    query = " ".join(query_parts).strip() or "python programming best practices"

    citations = await asyncio.to_thread(ctx.kb.query, query, 5)
    state.citations = citations
    if not citations:
        return []
    run_id = ctx.tracer.tool_run(
        "rag:retrieve",
        {"query": query[:200], "k": 5},
        {"citations": [c.model_dump() for c in citations]},
    )
    state.run_ids["rag"] = run_id
    return [
        AgentEvent(
            kind=EventKind.citations,
            citations=citations,
            provenance=[
                Provenance(
                    claim_id="citations",
                    tool="rag:retrieve",
                    run_id=run_id,
                    summary=f"{len(citations)} doc excerpt(s)",
                )
            ],
        )
    ]
