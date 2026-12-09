import json
from uuid import uuid4

import pytest

from app.api.routes import live as live_route
from app.learners.schemas import History, Learner
from app.sessions.transcript import SessionLog, TranscriptAssembler
from tests.conftest import MemoryRecorder, bearer, make_token


def test_same_speaker_deltas_form_one_turn():
    t = TranscriptAssembler()
    t.add("tutor", "Hallo ", 0, 300)
    t.add("tutor", "Mia!", 300, 600)
    assert t.take_completed() == []  # still being spoken
    t.add("learner", "Hallo.", 900, 1200)
    [turn] = t.take_completed()
    assert (turn.seq, turn.speaker, turn.text, turn.start_ms, turn.end_ms) == (
        0, "tutor", "Hallo Mia!", 0, 600,
    )
    [last] = t.take_all()
    assert (last.seq, last.speaker, last.text) == (1, "learner", "Hallo.")
    assert t.take_all() == []


def test_empty_turns_are_dropped_without_gaps():
    t = TranscriptAssembler()
    t.add("tutor", "  ")
    t.add("learner", "Ja")
    t.add("tutor", "Gut")
    assert [(x.seq, x.text) for x in t.take_all()] == [(0, "Ja"), (1, "Gut")]


def test_log_keeps_transcript_id_and_usage_and_ignores_audio():
    log = SessionLog()
    events = [
        {"type": "session.started", "session": {"id": "sess_123"}},
        {"type": "session.output_audio.delta", "delta": "AAAA"},
        {"type": "session.output_transcript.delta", "delta": "Guten Tag", "start_ms": 5},
        {"type": "session.input_transcript.delta", "delta": "Hallo", "end_ms": 900},
        {"type": "session.usage.updated", "usage": {"seconds": 12.5}},
    ]
    for e in events:
        log.observe(json.dumps(e))
    log.observe("not json {\"session.started\"")
    log.observe('["session.started"]')
    assert log.upstream_session_id == "sess_123"
    assert log.billed_seconds == 12.5
    assert [(t.speaker, t.text) for t in log.transcript.take_all()] == [
        ("tutor", "Guten Tag"), ("learner", "Hallo"),
    ]


@pytest.fixture
def fake_relay(monkeypatch):
    calls = {}

    async def relay(websocket, settings, start, on_event):
        calls["start"] = start
        on_event('{"type": "session.output_transcript.delta", "delta": "Hallo"}')
        await websocket.send_text('{"type": "session.started"}')
        return "client"

    monkeypatch.setattr(live_route, "relay", relay)
    return calls


def test_live_session_is_personalised_and_recorded(client, learners, fake_relay):
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, display_name="Mia", native_language="it")
    learners.histories[sub] = History(sessions=2)
    with client.websocket_connect("/v1/live", headers=bearer(make_token(sub))) as ws:
        assert json.loads(ws.receive_text())["type"] == "session.started"
    instructions = fake_relay["start"]["session"]["instructions"]
    assert "Call them Mia." in instructions and "talked 2 times before" in instructions
    [rec] = MemoryRecorder.instances
    assert rec.learner.id == sub
    assert rec.start_event is fake_relay["start"]
    assert rec.started and rec.finished == "client"
    assert rec.events == ['{"type": "session.output_transcript.delta", "delta": "Hallo"}']


def test_live_session_survives_a_database_outage(client, learners, fake_relay):
    async def down(*_):
        raise ConnectionError("db down")

    learners.get_or_create = down
    learners.history = down
    with client.websocket_connect("/v1/live", headers=bearer()) as ws:
        ws.receive_text()
    assert "Call them Mia." in fake_relay["start"]["session"]["instructions"]
