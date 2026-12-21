"""What "mastered" means to whom: an app that follows the grammar path
(`grammar_path@1` in `X-Pieces`) sees the stricter rule at A0 to A2, and how
far each pattern is; an app from before, and every learner at B1 or above,
sees exactly what they saw. (That it takes practice too:
tests/test_rule_practice.py; the rules here are practised.)"""

from datetime import UTC, datetime, timedelta

import pytest

from app.brain.mastery import OVER_DAYS
from app.content.topics import capability, follows_path
from app.grammar.practice import RulePractice
from tests.test_notebook import DAY, learner, talk
from tests.test_pieces_serving import ALL

NOW = datetime.now(UTC)
NEW = {"X-Pieces": f"{ALL},grammar_path@1"}
OLD = {"X-Pieces": ALL}
KEY = "case.accusative"


def test_which_app_follows_the_path():
    assert follows_path(capability(NEW["X-Pieces"]))
    for header in (None, "", ALL, "grammar_path@2", "grammar_path"):
        assert not follows_path(capability(header))


JUST_NOW = NOW - timedelta(minutes=20)


def evidence(uses: int, days: int, occurrences: int = 1, last=NOW - DAY, **kw) -> dict:
    """The columns of the stricter count (app/brain/mastery.py)."""
    return {"clean_uses": uses, "clean_days": days, "occurrences": occurrences,
            "clean_after": occurrences, "last_clean_at": last, **kw}


def seed(notebook, who) -> None:
    """Three clean talks in one evening (mastered by the old count), one mastered
    by both, one just begun, one that keeps slipping, one mastered before evidence
    was kept, and one mastered over days that the tutor's list never named (so the
    old count knows nothing of it)."""
    notebook.add_mistake(who, KEY, NOW - 5 * DAY, status="resolved", clean_sessions=3,
                         correct_uses=3, counted_at=JUST_NOW, updated_at=JUST_NOW,
                         **evidence(3, 1, 2))
    notebook.add_mistake(who, "gender.noun", NOW - 20 * DAY, status="resolved",
                         clean_sessions=4, counted_at=NOW - timedelta(minutes=10),
                         updated_at=JUST_NOW, **evidence(9, 4, resolved_at=JUST_NOW))
    notebook.add_mistake(who, "plural.noun", NOW - 3 * DAY, status="improving",
                         clean_sessions=1, **evidence(1, 1))
    notebook.add_mistake(who, "separable.prefix", NOW - DAY, occurrences=4)
    notebook.add_mistake(who, "negation.nicht_kein", NOW - 50 * DAY, status="resolved",
                         clean_sessions=5, updated_at=NOW - 30 * DAY)
    notebook.add_mistake(who, "preposition.choice", NOW - 30 * DAY,
                         updated_at=NOW - 2 * DAY,
                         **evidence(7, 4, resolved_at=NOW - 2 * DAY))


@pytest.fixture(autouse=True)
def _practised(course_state, monkeypatch):
    """Every rule is practised enough: these tests are about speaking."""
    class Enough(dict):
        def get(self, key, default=None):
            return RulePractice(right=9, days=4, lately="11111", stage=3)

    async def rules(learner_id):
        return Enough()

    monkeypatch.setattr(course_state, "rules", rules)
    monkeypatch.setattr("app.api.routes.course_state.rules_of", lambda cards: Enough())


def groups(body: dict) -> dict[str, list[str]]:
    return {name: [p["key"] for p in body[name]]
            for name in ("practising", "improving", "mastered")}


@pytest.mark.parametrize("header", [{}, OLD])
def test_an_app_from_before_gets_what_it_got(client, learners, notebook, header):
    mia, h = learner(learners, "A1")
    seed(notebook, mia)
    body = client.get("/v1/notebook/practice", headers=h | header).json()
    assert groups(body) == {
        "practising": ["separable.prefix", "preposition.choice"],
        "improving": ["plural.noun"], "mastered": ["gender.noun", KEY, "negation.nicht_kein"]}
    assert body["mastered"][0]["status"] == "resolved"
    assert "mastery" not in body["improving"][0]  # nothing it doesn't know
    course = client.get("/v1/me/course", headers=h | header).json()
    assert [p["key"] for p in course["patterns"]] == [
        "separable.prefix", "preposition.choice", "plural.noun"]
    stats = client.get("/v1/notebook", headers=h | header).json()["stats"]
    assert (stats["practising"], stats["improving"], stats["mastered"]) == (2, 1, 3)


def test_an_app_that_follows_the_path_sees_the_stricter_rule(client, learners, notebook):
    mia, h = learner(learners, "A1")
    seed(notebook, mia)
    body = client.get("/v1/notebook/practice", headers=h | NEW).json()
    assert groups(body) == {
        "practising": ["separable.prefix"], "improving": ["plural.noun", KEY],
        "mastered": ["gender.noun", "preposition.choice", "negation.nicht_kein"]}
    by_key = {p["key"]: p for name in groups(body) for p in body[name]}
    assert by_key[KEY]["status"] == "improving"
    assert by_key[KEY]["mastery"] == {
        "days": 1, "days_needed": OVER_DAYS.days, "uses": 3, "uses_needed": OVER_DAYS.uses,
        "spoken": False, "practised": True}
    assert by_key["gender.noun"]["mastery"]["spoken"] is True
    # What is still being learnt keeps coming with the course's state.
    course = client.get("/v1/me/course", headers=h | NEW).json()
    assert [p["key"] for p in course["patterns"]] == ["separable.prefix", "plural.noun", KEY]
    stats = client.get("/v1/notebook", headers=h | NEW).json()["stats"]
    assert (stats["practising"], stats["improving"], stats["mastered"]) == (1, 2, 3)


def test_enough_within_a_week_takes_one_more_day(client, learners, notebook):
    """Monday, Tuesday and Wednesday: three full dots would say it is done."""
    mia, h = learner(learners, "A1")
    notebook.add_mistake(mia, KEY, NOW - 9 * DAY, status="resolved", clean_sessions=3,
                         **evidence(7, 3))
    [pattern] = client.get("/v1/notebook/practice", headers=h | NEW).json()["improving"]
    assert pattern["mastery"] == {"days": 2, "days_needed": 3, "uses": 6, "uses_needed": 6,
                                  "spoken": False, "practised": True}


def test_at_b1_every_app_sees_what_it_saw(client, learners, notebook):
    mia, h = learner(learners, "B1")
    seed(notebook, mia)
    old = client.get("/v1/notebook/practice", headers=h | OLD).json()
    assert client.get("/v1/notebook/practice", headers=h | NEW).json() == old
    assert groups(old)["mastered"] == ["gender.noun", KEY, "negation.nicht_kein"]
    assert client.get("/v1/me/course", headers=h | NEW).json() == \
        client.get("/v1/me/course", headers=h | OLD).json()


def test_just_mastered_is_what_the_latest_review_mastered(client, learners, notebook):
    mia, h = learner(learners, "A1")
    talk(notebook, mia, NOW - timedelta(hours=1))
    seed(notebook, mia)
    # Mastered weeks ago by either count, and its row written again today.
    notebook.add_mistake(mia, "case.dative_preposition", NOW - 40 * DAY, status="resolved",
                         clean_sessions=3, counted_at=NOW - 20 * DAY, updated_at=JUST_NOW,
                         **evidence(9, 5, resolved_at=NOW - 20 * DAY))
    new = client.get("/v1/notebook", headers=h | NEW).json()
    assert [p["key"] for p in new["just_mastered"]] == ["gender.noun"]
    old = client.get("/v1/notebook", headers=h | OLD).json()
    assert [p["key"] for p in old["just_mastered"]] == [KEY]
