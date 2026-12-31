"""What they say to a suggested level (`PATCH /v1/me`, LearnerPatch.apply): it counts once,
and only while the suggestion stands."""

import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.learners.schemas import (
    CefrLevel,
    Learner,
    LearnerPatch,
    LevelSource,
    LevelStep,
    Preferences,
)
from tests.conftest import bearer, make_token

T0 = datetime(2026, 12, 20, 10, tzinfo=UTC)
UP = LevelStep.UP


def answer(who: Learner, taken: bool, to: str = "A2", kind: LevelStep = UP) -> dict:
    """The body the app sends."""
    name = who.offered(kind, CefrLevel(to)).name
    body = {"preferences": {"level_offer": {"offer": name, "taken": taken}}}
    return body | ({"level": to, "level_source": "tutor"} if taken else {})


@pytest.fixture
def mia(client, learners):
    """Mia at A1 since T0, and what her phones send."""
    who = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A1, onboarded_at=T0,
                  level_source=LevelSource.SELF_REPORTED, edited_at={"level": T0})
    learners.rows[who.id] = who

    class Phone:
        id = who.id
        headers = bearer(make_token(who.id))

        @property
        def now(self) -> Learner:
            return learners.rows[who.id]

        def sends(self, body: dict, *, hours: float = 1, key: str | None = None) -> dict:
            """So many hours after T0; the profile it gets back."""
            r = client.patch("/v1/me", json=body, headers=self.headers | {
                "Edited-At": (T0 + timedelta(hours=hours)).isoformat()} | (
                {"Idempotency-Key": key} if key else {}))
            assert r.status_code == 200, r.text
            return r.json()

    return Phone()


def said(me: dict) -> dict:
    return me["preferences"]["level_offer"]


def test_a_yes_changes_the_level_and_says_who_it_came_from(mia):
    me = mia.sends(answer(mia.now, True), hours=2)
    assert (me["level"], me["level_source"]) == ("A2", "tutor")
    assert said(me) == {"offer": f"up-A1-A2-{int(T0.timestamp())}-0", "taken": True,
                        "at": "2026-12-20T12:00:00Z", "noes": [], "came_from": "A1"}
    # Another one by hand afterwards is their own word again.
    me = mia.sends({"level": "B1"}, hours=3)
    assert (me["level"], me["level_source"]) == ("B1", "self_reported")


def test_a_no_changes_nothing_but_is_remembered(mia):
    before = mia.now
    me = mia.sends(answer(before, False), hours=2)
    assert (me["level"], me["level_source"]) == ("A1", "self_reported")
    assert said(me)["taken"] is False and said(me)["came_from"] is None
    assert mia.now.noes(UP) == [T0 + timedelta(hours=2)]
    assert mia.now.noes(LevelStep.DOWN) == mia.now.noes(LevelStep.BACK) == []
    assert mia.now.edited_at["level"] == T0


@pytest.mark.parametrize("change", [
    lambda b: b.pop("level_source"),  # a yes brings its level, and says so
    lambda b: b.pop("level") and b.pop("level_source"),
    lambda b: b.update(level="B1"),
    lambda b: b.update(level_source="course"),
    lambda b: b.pop("preferences"),  # `tutor` alone
    lambda b: b.update(preferences={}),
    lambda b: b.update(preferences={"level_offer": None}),
    lambda b: b["preferences"]["level_offer"].update(taken=False),
])
def test_a_yes_goes_with_its_level_and_only_so(client, mia, change):
    body = answer(mia.now, True)
    change(body)
    assert client.patch("/v1/me", json=body, headers=mia.headers).status_code == 422
    assert mia.now.level == "A1" and mia.now.preferences.level_offer is None


@pytest.mark.parametrize("taken", [True, False])
@pytest.mark.parametrize("wrong", [
    {"taken": None}, {"offer": None}, {"offer": "up"}, {"offer": "up-A1-A2-0"},
    {"offer": "up-A1-A2--1-0"}, {"offer": "up-A1-D2-0-0"}, {"offer": "over-A1-A2-0-0"},
    {"offer": f"up-A1-A2-{'1' * 60}-0"},
    {"at": T0.isoformat()}, {"noes": []}, {"came_from": "B2"},  # the server's to write
])
def test_an_answer_that_cannot_be_read_is_refused(client, mia, taken, wrong):
    mia.sends(answer(mia.now, False))
    before, body = mia.now, answer(mia.now, taken)
    body["preferences"]["level_offer"] |= wrong
    assert client.patch("/v1/me", json=body, headers=mia.headers).status_code == 422
    assert mia.now == before


def test_sent_twice_it_counts_once(mia):
    no = answer(mia.now, False)
    first = mia.sends(no, key="answer-1")
    assert mia.sends(no, key="answer-1") == first
    # And from their other phone, which had the same question open.
    assert said(mia.sends(no, hours=5, key="answer-2")) == said(first)
    assert len(mia.now.noes(UP)) == 1

    yes = answer(mia.now, True)
    assert mia.sends(yes, hours=30)["level"] == "A2"
    mia.sends({"level": "A1"}, hours=40)
    me = mia.sends(yes, hours=50)  # it lay in a queue for ten hours
    assert (me["level"], me["level_source"]) == ("A1", "self_reported")


def test_two_phones_say_two_things(mia):
    """The first answer the server hears counts; the other one's question is gone."""
    yes, no = answer(mia.now, True), answer(mia.now, False)
    mia.sends(no, hours=5)
    assert mia.sends(yes, hours=4)["level"] == "A1"
    assert mia.sends(yes, hours=6)["level"] == "A1"
    assert len(mia.now.noes(UP)) == 1
    mia.sends(answer(mia.now, True), hours=7)  # asked again
    assert mia.now.level == "A2"
    mia.sends(answer(mia.now, False, "B1"), hours=8)
    assert mia.sends(no, hours=9)["level"] == "A2" and len(mia.now.noes(UP)) == 1


@pytest.mark.parametrize("by_hand", [1, 3])
@pytest.mark.parametrize("taken", [True, False])
def test_a_level_set_by_hand_meanwhile_is_theirs(mia, taken, by_hand):
    """On another phone, before the answer or after it: this phone didn't know."""
    body = answer(mia.now, taken) | {"topics": ["food"]}
    mia.sends({"level": "B1"}, hours=by_hand)
    me = mia.sends(body, hours=2)
    assert (me["level"], me["level_source"]) == ("B1", "self_reported")
    assert "level_offer" not in me["preferences"]
    assert me["topics"] == ["food"]  # what else came with it counts
    # And back to the level it was about: that is another time.
    mia.sends({"level": "A1"}, hours=4)
    assert "level_offer" not in mia.sends(body, hours=5)["preferences"]


@pytest.mark.parametrize("taken", [True, False])
def test_the_clock_of_the_phone_may_be_wrong(mia, taken):
    """Its name says that the question came after all that was said before."""
    mia.sends(answer(mia.now, False), hours=2)
    me = mia.sends(answer(mia.now, taken), hours=-9000)
    assert (me["level"], me["level_source"]) == (
        ("A2", "tutor") if taken else ("A1", "self_reported"))
    assert said(me)["taken"] is taken and said(me)["came_from"] == ("A1" if taken else None)
    assert len(mia.now.noes(UP)) == (0 if taken else 2)
    assert mia.now.edited_at["level"] == T0 + timedelta(hours=2 if taken else 0)


def test_the_noes_are_forgotten_with_the_level(mia):
    mia.sends(answer(mia.now, False), hours=1)
    mia.sends({"level": "A2"}, hours=2)
    mia.sends({"level": "A1"}, hours=3)
    assert mia.now.noes(UP) == []
    me = mia.sends(answer(mia.now, False), hours=4)
    assert len(said(me)["noes"]) == 1  # (those from before aren't kept for ever)


def test_what_cannot_be_read_counts_as_nothing_said():
    for stored in ({"offer": "x"}, "yes", {"offer": "up-A1-A2-0-0", "taken": "perhaps"}):
        assert Preferences.model_validate({"level_offer": stored}).level_offer is None
    # One this server has another kind of: the rest of it still counts.
    newer = Preferences.model_validate({"level_offer": {
        "offer": "up-A1-A2-0-0", "taken": True, "why": "new"}, "address": "sie"})
    assert newer.level_offer.taken and newer.address == "sie"


def test_who_never_answered_hears_nothing_of_it(client):
    assert "level_offer" not in client.get("/v1/me", headers=bearer()).json()["preferences"]


# ---- What is noted ------------------------------------------------------------------------

def test_what_becomes_of_it_is_noted_once(mia, caplog):
    caplog.set_level(logging.INFO, logger="app.numbers.events")

    def noted(body: dict, **sent) -> list[str]:
        caplog.clear()
        mia.sends(body, **sent)
        return [r.getMessage() for r in caplog.records if r.name == "app.numbers.events"]

    def line(event: str, **more: str) -> list[str]:
        return [f"noted {event} for {mia.id} {more}"]

    no, up = answer(mia.now, False), {"kind": "up", "from": "A1", "to": "A2"}
    assert noted(no, hours=1, key="answer-1") == line("level.refused", **up)
    assert noted(no, hours=1, key="answer-1") == noted(no, hours=2) == []
    assert noted(answer(mia.now, True), hours=3) == line("level.taken", **up)
    assert noted({"level": "B2"}, hours=4) == line("level.by_hand", **{"from": "A2", "to": "B2"})
    assert noted({"level": "B2"}, hours=5) == []
    assert noted({"topics": ["food"]}, hours=6) == []
    # The course's own step isn't by hand, nor is a level of an older edit.
    assert noted({"level": "A0", "level_source": "course"}, hours=7) == []
    assert noted({"level": "A1"}, hours=6) == []


def test_the_first_level_is_no_change(client, caplog):
    caplog.set_level(logging.INFO, logger="app.numbers.events")
    h = bearer()
    client.patch("/v1/me", headers=h, json={"level": "B1"})
    client.patch("/v1/me", headers=h, json={"level": "A2", "onboarded": True})
    assert not caplog.records
    client.patch("/v1/me", headers=h, json={"level": "B1"})
    assert "level.by_hand" in caplog.text


def test_an_answer_before_any_level_was_set():
    """Somebody from before the server kept when things were set."""
    who = Learner(id=uuid4())
    after = LearnerPatch.model_validate(answer(who, True)).apply(who, T0)
    assert (after.level, after.preferences.level_offer.offer) == ("A2", "up-A1-A2-0-0")
