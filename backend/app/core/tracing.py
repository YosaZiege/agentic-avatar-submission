"""Session tracing: every tool run and every emitted event is logged as JSONL.

Run ids returned by :meth:`Tracer.tool_run` are the only evidence the agent may
cite when claiming that something happened (a test passed, a linter flagged a line).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..schemas.events import AgentEvent


class Tracer:
    def __init__(self, session_id: str, trace_dir: Path) -> None:
        self.session_id = session_id
        trace_dir.mkdir(parents=True, exist_ok=True)
        self.path = trace_dir / f"{session_id}.jsonl"

    def _append(self, record: dict[str, Any]) -> None:
        record = {"ts": datetime.now(UTC).isoformat(), **record}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")

    def event(self, event: AgentEvent) -> None:
        self._append({"type": "event", "event": event.model_dump(mode="json")})

    def tool_run(self, tool: str, inputs: dict[str, Any], outputs: dict[str, Any]) -> str:
        run_id = uuid4().hex[:12]
        self._append(
            {"type": "tool_run", "run_id": run_id, "tool": tool, "inputs": inputs, "outputs": outputs}
        )
        return run_id

    def node(self, name: str, status: str, detail: str | None = None) -> None:
        self._append({"type": "node", "node": name, "status": status, "detail": detail})
