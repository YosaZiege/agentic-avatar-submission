"""Node 1: parse the file, map function spans, halt cleanly on syntax errors."""

from __future__ import annotations

from ...schemas.events import AgentEvent, EventKind, Expression, Highlight
from ...tools.static_analysis import function_spans, syntax_error
from ..state import MentorState, RunContext


async def parse_node(state: MentorState, ctx: RunContext) -> list[AgentEvent]:
    error = syntax_error(state.code)
    if error is not None:
        state.diagnostics = [error]
        state.halted = True
        return [
            AgentEvent(
                kind=EventKind.speech,
                speech=(
                    f"I can't parse this file: {error.message} on line {error.line}. "
                    "Fix the syntax first and resubmit."
                ),
                expression=Expression.concerned,
                highlight=Highlight(
                    file=state.filename, lines=[error.line], kind="error", label=error.code
                ),
            )
        ]
    state.spans = function_spans(state.code)
    return []
