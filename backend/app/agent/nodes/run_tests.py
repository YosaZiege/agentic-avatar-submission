"""Nodes 8-9: run the generated tests on the buggy code, then on the fix.

Results come exclusively from the sandbox's pytest JSON report.
"""

from __future__ import annotations

from ...schemas.events import AgentEvent, EventKind, Panel, Provenance
from ...tools.sandbox import SandboxResult
from ..state import MentorState, RunContext


async def _run(state: MentorState, ctx: RunContext, phase: str, code: str) -> list[AgentEvent]:
    if not state.tests:
        return [AgentEvent.error_event("No tests were generated; skipping sandbox run.")]
    result: SandboxResult = await ctx.sandbox.run_tests(code, state.tests)
    run_id = ctx.tracer.tool_run(
        f"sandbox:{phase}",
        {"image": getattr(ctx.sandbox, "image", "unknown"), "phase": phase},
        result.model_dump(),
    )
    state.run_ids[f"sandbox:{phase}"] = run_id
    if phase == "before":
        state.before = result
    else:
        state.after = result
    return [
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="test_report",
                title=f"pytest on {phase} code",
                payload={"phase": phase, **result.model_dump()},
            ),
            provenance=[
                Provenance(
                    claim_id=f"tests-{phase}",
                    tool=f"sandbox:{phase}",
                    run_id=run_id,
                    summary=result.summary,
                )
            ],
        )
    ]


async def run_before_node(state: MentorState, ctx: RunContext) -> list[AgentEvent]:
    return await _run(state, ctx, "before", state.code)


async def run_after_node(state: MentorState, ctx: RunContext) -> list[AgentEvent]:
    if state.fixed_code is None:
        return [AgentEvent.error_event("No fix available; skipping verification run.")]
    return await _run(state, ctx, "after", state.fixed_code)
