"""The deterministic mentor graph.

Nodes run in a fixed order. The LLM never chooses the next step; it only produces
structured content inside nodes. Any node may halt the run (e.g. syntax error).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable

from ..schemas.events import AgentEvent
from .nodes import (
    NODES,
    analyze_node,
    classify_node,
    explain_node,
    fix_node,
    parse_node,
    retrieve_node,
    run_after_node,
    run_before_node,
    testgen_node,
    verify_node,
)
from .state import MentorState, RunContext

Node = Callable[[MentorState, RunContext], Awaitable[list[AgentEvent]]]

DIAGNOSE_NODES: list[Node] = [
    parse_node,
    analyze_node,
    classify_node,
    retrieve_node,
    explain_node,
]

FIX_NODES: list[Node] = [fix_node]

VERIFY_NODES: list[Node] = [
    testgen_node,
    run_before_node,
    run_after_node,
    verify_node,
]


class MentorGraph:
    def __init__(self, ctx: RunContext, nodes: list[Node] | None = None) -> None:
        self.ctx = ctx
        self.nodes = nodes or NODES
        self.last_state: MentorState | None = None

    async def run_nodes(
        self,
        state: MentorState,
        nodes: list[Node],
        *,
        emit_started: bool = True,
        final_status: str = "done",
    ) -> AsyncIterator[AgentEvent]:
        self.last_state = state
        if emit_started:
            yield AgentEvent.status_event("started")
        for node in nodes:
            name = node.__name__.removesuffix("_node")
            self.ctx.tracer.node(name, "start")
            yield AgentEvent.status_event(f"running:{name}")
            try:
                events = await node(state, self.ctx)
            except Exception as exc:  # noqa: BLE001 - surfaced to the user as an event
                self.ctx.tracer.node(name, "error", str(exc))
                yield AgentEvent.error_event(f"{name}: {exc}")
                yield AgentEvent.status_event("done")
                return
            for event in events:
                self.ctx.tracer.event(event)
                yield event
            self.ctx.tracer.node(name, "done")
            if state.halted:
                yield AgentEvent.status_event("done")
                return
        if final_status != "done":
            yield AgentEvent.status_event(final_status)
        yield AgentEvent.status_event("done")

    async def stream(self, code: str, filename: str = "main.py") -> AsyncIterator[AgentEvent]:
        state = MentorState(code=code, filename=filename)
        async for event in self.run_nodes(state, self.nodes):
            yield event
