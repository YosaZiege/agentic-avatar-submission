"""The event contract between the mentor backend and the avatar frontend.

Every event is one of the following kinds. The frontend renders events; it never
invents content. Claims about tool output must carry provenance entries whose
run ids exist in the session trace.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return uuid4().hex


class EventKind(str, Enum):
    status = "status"
    speech = "speech"
    highlight = "highlight"
    expression = "expression"
    gesture = "gesture"
    panel = "panel"
    citations = "citations"
    provenance = "provenance"
    error = "error"


class Expression(str, Enum):
    neutral = "neutral"
    thinking = "thinking"
    happy = "happy"
    confused = "confused"
    concerned = "concerned"


class Gesture(str, Enum):
    idle = "idle"
    point_screen = "point_screen"
    nod = "nod"
    shrug = "shrug"


class Highlight(BaseModel):
    file: str = "main.py"
    lines: list[int] = Field(default_factory=list)
    kind: Literal["error", "warning", "info", "fix"] = "error"
    label: str | None = None


class Citation(BaseModel):
    doc: str
    section: str | None = None
    chunk_id: str
    score: float | None = None
    excerpt: str | None = None


class Provenance(BaseModel):
    """A claim is only allowed into speech if it points at a tool run."""

    claim_id: str
    tool: str
    run_id: str
    summary: str | None = None


class Panel(BaseModel):
    kind: Literal["diagnostics", "diff", "test_report", "classifier", "citations", "issues"]
    title: str
    payload: dict[str, Any] = Field(default_factory=dict)


class AgentEvent(BaseModel):
    id: str = Field(default_factory=_new_id)
    ts: datetime = Field(default_factory=_now)
    kind: EventKind
    speech: str | None = None
    highlight: Highlight | None = None
    expression: Expression | None = None
    gesture: Gesture | None = None
    panel: Panel | None = None
    citations: list[Citation] = Field(default_factory=list)
    provenance: list[Provenance] = Field(default_factory=list)
    status: str | None = None
    error: str | None = None

    @classmethod
    def status_event(cls, status: str) -> AgentEvent:
        return cls(kind=EventKind.status, status=status)

    @classmethod
    def say(
        cls,
        speech: str,
        *,
        expression: Expression | None = None,
        gesture: Gesture | None = None,
        provenance: list[Provenance] | None = None,
    ) -> AgentEvent:
        return cls(
            kind=EventKind.speech,
            speech=speech,
            expression=expression,
            gesture=gesture,
            provenance=provenance or [],
        )

    @classmethod
    def error_event(cls, message: str) -> AgentEvent:
        return cls(kind=EventKind.error, error=message, speech=message)
