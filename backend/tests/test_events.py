from datetime import datetime

from app.schemas.events import (
    AgentEvent,
    Citation,
    EventKind,
    Expression,
    Highlight,
    Panel,
    Provenance,
)


def test_speech_event_roundtrip():
    event = AgentEvent.say(
        "hello", expression=Expression.happy, provenance=[Provenance(claim_id="c", tool="t", run_id="r")]
    )
    raw = event.model_dump_json()
    restored = AgentEvent.model_validate_json(raw)
    assert restored.kind == EventKind.speech
    assert restored.speech == "hello"
    assert restored.provenance[0].run_id == "r"
    assert isinstance(restored.ts, datetime)


def test_panel_event_with_citations():
    event = AgentEvent(
        kind=EventKind.panel,
        panel=Panel(kind="diagnostics", title="Static analysis", payload={"count": 2}),
        citations=[Citation(doc="python-docs", section="Sequences", chunk_id="c1", score=0.2)],
        highlight=Highlight(lines=[1, 2], kind="warning"),
    )
    data = event.model_dump(mode="json")
    assert data["panel"]["kind"] == "diagnostics"
    assert data["citations"][0]["chunk_id"] == "c1"


def test_error_event_speaks_the_error():
    event = AgentEvent.error_event("boom")
    assert event.kind == EventKind.error
    assert event.speech == "boom"
