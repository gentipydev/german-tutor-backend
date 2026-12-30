import asyncio
import json
from uuid import uuid4

import pytest

from app.api.routes import live as live_route
from app.brain.base import FallbackBrain
from app.brain.session import get_brain_factory
from app.main import app
from app.learners.schemas import History, Learner
from app.sessions.transcript import SessionLog, TranscriptAssembler
from tests.conftest import MemoryRecorder, RecordingBrain, bearer, make_token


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

    async def relay(websocket, settings, start, on_event, brain=None, guard=None,
                    replaced=None):
        calls["brain"] = brain
        calls["guard"] = guard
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
        # An A1 learner's calls have limits since the course (phase 3): the
        # app hears them first, then GPT-Live's events as before.
        assert json.loads(ws.receive_text())["type"] == "call.limits"
        assert json.loads(ws.receive_text())["type"] == "session.started"
    instructions = fake_relay["start"]["session"]["instructions"]
    assert "Call them Mia." in instructions and "talked 2 times before" in instructions
    [rec] = MemoryRecorder.instances
    assert rec.learner.id == sub
    assert rec.start_event is fake_relay["start"]
    assert rec.started and rec.finished == "client"
    assert rec.events == ['{"type": "session.output_transcript.delta", "delta": "Hallo"}']
    # The session's brain is built for this learner and stopped at the end.
    [brain] = RecordingBrain.instances
    assert fake_relay["brain"] is brain
    assert brain.built_with["learner"].id == sub and brain.built_with["session_id"] is None
    assert brain.detached == 1


def test_a_brain_that_cant_be_built_is_replaced_by_the_fallback(client, fake_relay):
    def broken(**_):
        raise RuntimeError("no brain today")

    app.dependency_overrides[get_brain_factory] = lambda: broken
    with client.websocket_connect("/v1/live", headers=bearer()) as ws:
        ws.receive_text()
    assert isinstance(fake_relay["brain"], FallbackBrain)


def test_live_session_survives_a_database_outage(client, learners, fake_relay):
    async def down(*_):
        raise ConnectionError("db down")

    learners.get_or_create = down
    learners.history = down
    with client.websocket_connect("/v1/live", headers=bearer()) as ws:
        ws.receive_text()
    assert "Call them Mia." in fake_relay["start"]["session"]["instructions"]


def test_a_memory_outage_never_stops_a_session(client, learners, memories, fake_relay,
                                               monkeypatch):
    from app.brain.memory import PatternMemory, WordMemory
    from app.core.config import get_settings
    from tests.conftest import settings

    app.dependency_overrides[get_settings] = lambda: settings(brain_enabled=True)
    monkeypatch.setattr(live_route, "LOAD_TIMEOUT", 0.2)
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, display_name="Mia", level="A2")
    learners.histories[sub] = History(sessions=2)
    memories.patterns[sub] = {"gender.noun": PatternMemory("gender.noun", 4, 2)}
    memories.words[sub] = {("haus", "noun"): WordMemory("Haus", "noun", "das", "house")}

    def connect() -> str:
        with client.websocket_connect("/v1/live", headers=bearer(make_token(sub))) as ws:
            ws.receive_text()
        return fake_relay["start"]["session"]["instructions"]

    text = connect()  # remembered: in the prompt, and handed to the brain
    assert "What you remember" in text and "das Haus. Bring one" in text
    assert "Delegation policy:" in text
    assert RecordingBrain.instances[-1].built_with["memory"].loaded

    memories.fail = ConnectionError("db down")
    text = connect()
    assert "What you remember" not in text and "talked 2 times before" in text
    assert RecordingBrain.instances[-1].built_with["memory"].loaded is False

    memories.fail, memories.delay = None, 5.0  # too slow: start without it
    text = connect()
    assert "What you remember" not in text and "talked 2 times before" in text
    assert RecordingBrain.instances[-1].built_with["memory"].loaded is False

    memories.delay = 0.0
    learners.history = lambda _: asyncio.sleep(5)  # a history that never comes
    text = connect()
    assert "first conversation" not in text and "talked" not in text
    assert "What you remember" in text


def test_with_the_brain_off_no_memory_is_loaded(client, learners, memories, fake_relay):
    memories.fail = AssertionError("must not be asked")
    with client.websocket_connect("/v1/live", headers=bearer()) as ws:
        ws.receive_text()
    assert RecordingBrain.instances[-1].built_with["memory"] is None
    assert "Never delegate" in fake_relay["start"]["session"]["instructions"]
