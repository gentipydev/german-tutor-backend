"""What a learner has practised of a rule, as their phone keeps it (the card
`rule:<pattern>`): read leniently, and enough of it is half of mastering a
rule. The other half is speaking (app/brain/mastery.py)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.course_state.schemas import CardIn
from app.grammar.practice import ENOUGH_DAYS, ENOUGH_RIGHT, RulePractice, rules_of
from tests.test_notebook import DAY, learner, talk
from tests.test_rule_standing import KEY, NEW, OLD, groups

NOW = datetime.now(UTC)


def state(right: int = ENOUGH_RIGHT, wrong: int = 0, days: int = ENOUGH_DAYS,
          lately: str = "11111") -> dict:
    return {"p": {"r": right, "w": wrong, "d": days, "on": "2026-12-20", "l": lately}}


def test_enough_is_often_right_on_several_days_and_right_lately():
    assert RulePractice.of(state()).enough
    assert not RulePractice.of(state(right=ENOUGH_RIGHT - 1)).enough
    assert not RulePractice.of(state(right=40, days=ENOUGH_DAYS - 1)).enough
    assert RulePractice.of(state(lately="0000011110")).enough  # one slip of the last five
    assert not RulePractice.of(state(lately="1111100")).enough
    assert not RulePractice().enough


@pytest.mark.parametrize("junk", [
    None, {}, {"p": None}, {"p": []}, {"p": {"r": "9", "w": None, "d": True, "l": 11111}},
    {"p": {"r": -4, "d": 3.5, "l": "11x11"}}, {"due": "2026-12-25"}])
def test_what_cant_be_read_is_nothing_practised(junk):
    assert not RulePractice.of(junk).enough
    assert RulePractice.of(junk).right == 0


def test_the_rules_are_found_among_the_learners_cards():
    cards = {"rule:case.accusative": state(), "g:case.accusative": {"n": 9},
             "word:baecker/brot": {"n": 3}, "rule:not a rule": state()}
    assert set(rules_of(cards.items())) == {"case.accusative"}


# ---- Mastered: both --------------------------------------------------------------------

def spoken(notebook, who) -> None:
    """A pattern speaking has shown enough of, a moment ago."""
    notebook.add_mistake(who, KEY, NOW - 20 * DAY, status="resolved", clean_sessions=4,
                         clean_uses=8, clean_days=4, resolved_at=NOW - timedelta(minutes=20),
                         updated_at=NOW - timedelta(minutes=20))


def practise(client, h, **kw) -> None:
    r = client.post("/v1/me/course/cards", headers=h, json={"cards": [
        {"key": f"rule:{KEY}", "state": state(**kw), "edited_at": NOW.isoformat()}]})
    assert r.json() == {"stored": 1}


def test_mastering_a_rule_takes_speaking_and_practice(client, learners, notebook):
    mia, h = learner(learners, "A1")
    talk(notebook, mia, NOW - timedelta(hours=1))
    spoken(notebook, mia)
    body = client.get("/v1/notebook/practice", headers=h | NEW).json()
    assert groups(body) == {"practising": [], "improving": [KEY], "mastered": []}
    [pattern] = body["improving"]
    assert pattern["status"] == "improving"
    assert pattern["mastery"]["spoken"] is True and pattern["mastery"]["practised"] is False
    overview = client.get("/v1/notebook", headers=h | NEW).json()
    assert overview["just_mastered"] == [] and overview["stats"]["mastered"] == 0
    # It keeps coming with the course's state until it is practised too.
    course = client.get("/v1/me/course", headers=h | NEW).json()
    assert [p["key"] for p in course["patterns"]] == [KEY]

    practise(client, h)
    body = client.get("/v1/notebook/practice", headers=h | NEW).json()
    assert groups(body) == {"practising": [], "improving": [], "mastered": [KEY]}
    assert body["mastered"][0]["mastery"]["practised"] is True
    overview = client.get("/v1/notebook", headers=h | NEW).json()
    assert [p["key"] for p in overview["just_mastered"]] == [KEY]
    assert client.get("/v1/me/course", headers=h | NEW).json()["patterns"] == []


def test_practice_alone_masters_nothing(client, learners, notebook):
    mia, h = learner(learners, "A1")
    notebook.add_mistake(mia, KEY, NOW - DAY, status="improving", clean_sessions=1,
                         clean_uses=1, clean_days=1)
    practise(client, h, right=60, days=20)
    body = client.get("/v1/notebook/practice", headers=h | NEW).json()
    assert groups(body)["improving"] == [KEY]
    assert body["improving"][0]["mastery"] == {
        "days": 1, "days_needed": 3, "uses": 1, "uses_needed": 6, "spoken": False,
        "practised": True}


def test_a_rule_that_slips_in_practice_isnt_mastered_until_it_holds(client, learners, notebook):
    mia, h = learner(learners, "A1")
    spoken(notebook, mia)
    practise(client, h, right=30, wrong=2, days=9, lately="1111100")
    assert groups(client.get("/v1/notebook/practice", headers=h | NEW).json())[
        "improving"] == [KEY]


def test_apps_from_before_and_b1_are_asked_nothing_of_practice(client, learners, notebook,
                                                              course_state):
    mia, h = learner(learners, "A1")
    spoken(notebook, mia)
    for header in ({}, OLD):
        assert groups(client.get("/v1/notebook/practice", headers=h | header).json())[
            "mastered"] == [KEY]
    ben, hb = learner(learners, "B1")
    spoken(notebook, ben)
    assert groups(client.get("/v1/notebook/practice", headers=hb | NEW).json())[
        "mastered"] == [KEY]


def test_a_card_is_small():
    """A few numbers for each rule: far below what a card may hold."""
    import json

    CardIn(key="rule:case.two_way_preposition", state=state(right=9999, wrong=999, days=999,
                                                            lately="1" * 10), edited_at=NOW)
    assert len(json.dumps(state(right=9999, wrong=999, days=999, lately="1" * 10))) < 90
