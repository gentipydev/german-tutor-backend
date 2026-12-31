"""Where a suggested level is said: with the start-up call, and at GET /v1/me/level-offer.
Only while the feature `level` is on, and to an app that asked."""

import asyncio
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.api.routes import level as routes
from app.core.config import get_settings
from app.learners.schemas import CefrLevel, Learner
from app.level_offer.rules import Heard
from app.main import app
from tests.conftest import bearer, make_token, settings


@pytest.fixture
def mia(client, learners, level_talks):
    """Somebody at A1 whose last talks sounded like A2, with the feature on."""
    app.dependency_overrides[get_settings] = lambda: settings(features="level, help")
    who, now = uuid4(), datetime.now(UTC)
    learners.rows[who] = Learner(id=who, level=CefrLevel.A1)
    level_talks.heard[who] = [Heard(now - timedelta(days=d), CefrLevel.A2) for d in (1, 2, 4)]
    return who


OFFER = {"kind": "up", "level": "A1", "to": "A2", "name": "up-A1-A2-0-0"}


def test_it_comes_with_the_start_up_call_and_is_said_again(client, mia):
    h = bearer(make_token(mia))
    start = client.get("/v1/bootstrap?can=help,level", headers=h)
    assert start.json()["features"] == ["help", "level"]
    assert start.json()["level_offer"] == OFFER
    pieces = client.get("/v1/bootstrap?can=level", headers=h | {"X-Pieces": "words@1"})
    assert pieces.json()["level_offer"] == OFFER and "catalog" in pieces.json()
    assert client.get("/v1/me/level-offer", headers=h).json() == {"offer": OFFER}

    # Answered, it is gone: also from the start-up call the phone has kept.
    client.patch("/v1/me", headers=h, json={"preferences": {"level_offer": {
        "offer": OFFER["name"], "taken": False}}})
    assert client.get("/v1/me/level-offer", headers=h).json() == {"offer": None}
    again = client.get("/v1/bootstrap?can=help,level",
                       headers=h | {"If-None-Match": start.headers["etag"]})
    assert again.status_code == 200 and "level_offer" not in again.json()


def test_an_app_that_does_not_ask_gets_the_answer_it_always_got(client, mia):
    h = bearer(make_token(mia))
    asked = client.get("/v1/bootstrap?can=help", headers=h)
    plain = client.get("/v1/bootstrap", headers=h)
    assert not {"level_offer", "level"} & {*asked.json(), *asked.json()["features"]}
    app.dependency_overrides[get_settings] = lambda: settings(features="help")
    for query, before in ("?can=help", asked), ("", plain), ("?can=help,level", asked):
        assert client.get(f"/v1/bootstrap{query}", headers=h).content == before.content
    assert client.get("/v1/me/level-offer", headers=h).status_code == 404


def test_the_start_up_call_never_waits_or_fails_for_it(client, mia, level_talks, monkeypatch):
    h = bearer(make_token(mia))
    monkeypatch.setattr(routes, "PATIENCE", 0.05)

    async def refuses(*_):
        raise ConnectionError("the database is away")

    async def dawdles(*_):
        await asyncio.sleep(30)

    for last in refuses, dawdles:
        monkeypatch.setattr(level_talks, "last", last)
        began = time.monotonic()
        r = client.get("/v1/bootstrap?can=level", headers=h)
        assert r.status_code == 200 and "level_offer" not in r.json()
        assert r.json()["allowance"] is not None
        assert time.monotonic() - began < 5


def test_an_answer_counts_though_it_was_switched_off_meanwhile(client, mia):
    """A phone that was offline sends what its learner said: they go by it already."""
    app.dependency_overrides[get_settings] = lambda: settings(features="help")
    me = client.patch("/v1/me", headers=bearer(make_token(mia)), json={
        "level": "A2", "level_source": "tutor",
        "preferences": {"level_offer": {"offer": OFFER["name"], "taken": True}}}).json()
    assert (me["level"], me["level_source"]) == ("A2", "tutor")


def test_nobody_hears_of_somebody_elses(client, mia):
    assert client.get("/v1/me/level-offer").status_code == 401
    assert client.get("/v1/me/level-offer", headers=bearer()).json() == {"offer": None}
