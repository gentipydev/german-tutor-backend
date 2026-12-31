"""KEEP_TRANSCRIPTS_DAYS: when the server forgets what was said (the SQL
itself: tests/integration/test_forget_db.py)."""

import asyncio
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import get_settings
from app.main import app
from app.sessions import forget
from tests.conftest import settings


class Told:
    """The transcripts, as the server's clean-up sees them."""

    def __init__(self, fail_first: bool = False) -> None:
        self.calls: list[tuple[datetime, timedelta]] = []
        self._fail = fail_first

    async def forget(self, now: datetime, keep: timedelta) -> int:
        self.calls.append((now, keep))
        if self._fail and len(self.calls) == 1:
            raise ConnectionError("no database for a moment")
        return 1


def test_nothing_is_forgotten_until_a_period_is_chosen():
    assert settings().keep_transcripts_days is None
    assert settings(keep_transcripts_days="").keep_transcripts_days is None
    assert settings(keep_transcripts_days="90").keep_transcripts_days == 90
    with pytest.raises(ValidationError):
        settings(keep_transcripts_days="0")


def serve(told: Told, until, **kw) -> None:
    """Runs the server until something is so (at most 2 s)."""
    app.dependency_overrides[get_settings] = lambda: settings(
        pieces_check_seconds=0, features="", **kw)
    app.dependency_overrides[forget.get_transcripts] = lambda: told
    try:
        with TestClient(app) as c:
            assert c.get("/health").status_code == 200
            give_up = time.monotonic() + 2
            while not until() and time.monotonic() < give_up:
                time.sleep(0.01)
    finally:
        app.dependency_overrides.clear()


def test_the_server_forgets_what_is_older_than_the_period(monkeypatch):
    monkeypatch.setattr(forget, "FIRST_AFTER", 0.0)
    told = Told()
    serve(told, lambda: told.calls, keep_transcripts_days=90)
    (now, keep), = told.calls
    assert keep == timedelta(days=90)
    assert abs(now - datetime.now(UTC)) < timedelta(seconds=10)


def test_without_a_period_the_server_forgets_nothing(monkeypatch):
    monkeypatch.setattr(forget, "FIRST_AFTER", 0.0)
    told = Told()
    waited = time.monotonic() + 0.2
    serve(told, lambda: time.monotonic() > waited)
    assert told.calls == []


def test_the_reviews_left_over_start_first():
    """A review a stopped server still owed needs the words: the clean-up
    waits a moment after the start."""
    told = Told()
    waited = time.monotonic() + 0.2
    serve(told, lambda: time.monotonic() > waited, keep_transcripts_days=1)
    assert told.calls == [] and forget.FIRST_AFTER >= 30


def test_a_pass_that_fails_is_not_the_last():
    told = Told(fail_first=True)

    async def scenario() -> None:
        task = asyncio.create_task(forget.forget_forever(
            told, timedelta(days=30), first=0, every=0.001))
        async with asyncio.timeout(2):
            while len(told.calls) < 3:
                await asyncio.sleep(0.001)
        task.cancel()

    asyncio.run(scenario())
    assert len(told.calls) >= 3
