"""When a call can't start or breaks (the audit of 2026-12-22, item 4): the app
hears quickly what it can do about it, and never our own error texts."""

import asyncio
import json
import time

import pytest
from fastapi import WebSocketDisconnect
from sqlalchemy.dialects import postgresql
from starlette.testclient import WebSocketDenialResponse

from app.api.routes import live as live_route
from app.core.security import AuthUnavailable, get_verifier
from app.learners.schemas import CefrLevel
from app.live.line import Lines
from app.live.relay import session_start
from app.main import app
from app.sessions import recorder as recorder_module
from app.sessions.recorder import SessionRecorder, get_recorder_factory
from tests.conftest import MemoryRecorder, bearer, settings
from tests.test_live_delegation import App, Live, run
from tests.test_persona import learner


def test_a_sign_in_check_that_is_down_is_no_expired_sign_in(client):
    """A socket closed before it is accepted reaches the phone as a 403, and
    a 403 there means "sign in again". Keys we can't fetch are our problem."""
    class Down:
        def verify(self, token):
            raise AuthUnavailable("no keys")

    app.dependency_overrides[get_verifier] = Down
    with pytest.raises(WebSocketDenialResponse) as e:
        with client.websocket_connect("/v1/live", headers=bearer()):
            pass
    assert e.value.status_code == 503


@pytest.fixture
def broken_relay(monkeypatch):
    async def relay(*_, **__):
        raise RuntimeError("server rejected wss://api.openai.com with key sk-123")

    monkeypatch.setattr(live_route, "relay", relay)


def _heard(client) -> list[dict]:
    got = []
    with client.websocket_connect("/v1/live", headers=bearer()) as ws:
        while True:
            try:
                got.append(ws.receive_json())
            except WebSocketDisconnect:
                return got


def test_a_call_that_fails_gives_a_code_and_keeps_the_reason_in_the_log(
        client, broken_relay, caplog):
    error = _heard(client)[-1]
    assert error["type"] == "error" and error["error"]["code"] == "upstream"
    assert "sk-123" not in json.dumps(error) and "openai" not in json.dumps(error)
    assert "sk-123" in caplog.text
    assert MemoryRecorder.instances[-1].finished == "error"


def test_a_slow_database_does_not_hold_up_the_call(client, broken_relay, monkeypatch):
    class Slow(MemoryRecorder):
        async def start(self) -> None:
            await asyncio.sleep(5)

    app.dependency_overrides[get_recorder_factory] = lambda: Slow
    monkeypatch.setattr(live_route, "LOAD_TIMEOUT", 0.2)
    before = time.monotonic()
    assert [e["type"] for e in _heard(client)] == ["call.limits", "error"]
    assert time.monotonic() - before < 2


class SlowDatabase:
    """Takes its time to commit the conversation's row, or can't. When the
    waiting is given up, it hangs."""

    def __init__(self, seconds: float = 0.0, fails: bool = False) -> None:
        self.seconds, self.fails = seconds, fails
        self.written: list[dict] = []
        self.made = asyncio.Event()

    def __call__(self) -> "SlowDatabase":
        return self

    begin = __call__

    async def __aenter__(self) -> "SlowDatabase":
        return self

    async def __aexit__(self, error, *_) -> None:
        if error is asyncio.CancelledError:
            await asyncio.sleep(5)
        if self.made.is_set():
            return
        await asyncio.sleep(self.seconds)
        self.made.set()
        if self.fails:
            raise ConnectionError("the database has gone")

    async def execute(self, statement) -> None:
        self.written.append({"table": statement.table.name,
                             **statement.compile(dialect=postgresql.dialect()).params})


def _recorded(database: SlowDatabase, monkeypatch) -> SessionRecorder:
    """A conversation whose call didn't wait for its row."""
    monkeypatch.setattr(recorder_module, "_ROW_WITHIN", 0.3)

    async def main() -> SessionRecorder:
        mia = learner(level=CefrLevel.A2)
        rec = SessionRecorder(database, mia, session_start(settings(), mia))
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(rec.start(), 0.05)
        assert rec.session_id is not None  # the app asks for its recap with it
        rec.observe(json.dumps({"type": "session.input_transcript.delta",
                                "delta": "Ich heiße Mia.", "start_ms": 0, "end_ms": 900}))
        await asyncio.wait_for(rec.finish("client"), 1)
        return rec

    return asyncio.run(main())


def test_a_slow_database_loses_nothing_of_the_conversation(monkeypatch):
    """The call begins without waiting any longer; its record comes later, and
    has an end: a row without one counts as a call that is still running."""
    database = SlowDatabase(seconds=0.2)
    rec = _recorded(database, monkeypatch)
    row, turn, end = database.written
    assert row["table"] == "tutor_sessions" and row["id"] == rec.session_id
    assert "Ich heiße Mia." in turn.values() and rec.session_id in turn.values()
    assert end["table"] == "tutor_sessions" and end["end_reason"] == "client"


@pytest.mark.parametrize("database", [SlowDatabase(seconds=0.1, fails=True),
                                      SlowDatabase(seconds=5)])
def test_without_its_row_nothing_is_written(monkeypatch, database):
    """It couldn't be made, or never came: there is nothing to review."""
    rec = _recorded(database, monkeypatch)
    assert len(database.written) == 1 and rec.session_id is None


@pytest.mark.parametrize("fails", [True, False])
def test_a_phone_that_hung_up_first_is_no_error(client, monkeypatch, fails):
    """Starlette raises WebSocketDisconnect from a send to a phone that has
    gone; it used to end the route with an unhandled exception."""
    async def relay(*_, **__):
        if fails:
            raise RuntimeError("upstream went with it")
        return "client"

    class Gone:
        async def accept(self) -> None: ...
        async def receive_text(self) -> str:
            await asyncio.Event().wait()
        async def send_text(self, raw) -> None:
            raise WebSocketDisconnect(1006)
        async def close(self, code=1000) -> None:
            raise WebSocketDisconnect(1006)

    monkeypatch.setattr(live_route, "relay", relay)
    given = {name: app.dependency_overrides[dep]() for name, dep in {
        "settings": live_route.get_settings, "learners": live_route.get_learner_repo,
        "recorders": live_route.get_recorder_factory, "brains": live_route.get_brain_factory,
        "memories": live_route.get_memory_repo, "reviews": live_route.get_review_spawner,
        "content": live_route.get_content_cache, "topics": live_route.get_topic_repo,
        "calls": live_route.get_call_log}.items()}
    given["lines"] = Lines()
    asyncio.run(live_route.live(websocket=Gone(), learner=learner(), **given))
    assert MemoryRecorder.instances[-1].finished == ("error" if fails else "client")


def test_a_phone_that_vanishes_while_he_talks_hung_up():
    """His audio goes out ten times a second, so a phone that is gone is
    noticed there first. That is the learner's leaving, not our error."""
    class Vanished(App):
        async def send_text(self, raw: str) -> None:
            raise WebSocketDisconnect(1006)

    talk = {"type": "session.output_transcript.delta", "delta": "Hallo"}
    assert run(Live([talk]), Vanished(patience=5)) == "client"
