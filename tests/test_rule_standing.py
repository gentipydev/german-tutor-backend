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


def seed(notebook, who) -> None:
    """Three clean talks in one evening (mastered by the old count), a
    pattern mastered over days, one just begun and one that keeps slipping."""
    notebook.add_mistake(who, KEY, NOW - 5 * DAY, status="improving", occurrences=2,
                         clean_sessions=3, correct_uses=3, clean_uses=3, clean_days=1,
                         updated_at=NOW - timedelta(minutes=20))
    notebook.add_mistake(who, "gender.noun", NOW - 20 * DAY, status="resolved",
                         clean_sessions=4, clean_uses=9, clean_days=4,
                         resolved_at=NOW - timedelta(minutes=20),
                         updated_at=NOW - timedelta(minutes=20))
    notebook.add_mistake(who, "plural.noun", NOW - 3 * DAY, status="improving",
                         clean_sessions=1, clean_uses=1, clean_days=1)
    notebook.add_mistake(who, "separable.prefix", NOW - DAY, occurrences=4)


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
    assert groups(body) == {"practising": ["separable.prefix"], "improving": ["plural.noun"],
                            "mastered": ["gender.noun", KEY]}
    assert body["mastered"][0]["status"] == "resolved"
    assert "mastery" not in body["improving"][0]  # nothing it doesn't know
    course = client.get("/v1/me/course", headers=h | header).json()
    assert [p["key"] for p in course["patterns"]] == ["separable.prefix", "plural.noun"]
    stats = client.get("/v1/notebook", headers=h | header).json()["stats"]
    assert (stats["practising"], stats["improving"], stats["mastered"]) == (1, 1, 2)


def test_an_app_that_follows_the_path_sees_the_stricter_rule(client, learners, notebook):
    mia, h = learner(learners, "A1")
    seed(notebook, mia)
    body = client.get("/v1/notebook/practice", headers=h | NEW).json()
    assert groups(body) == {"practising": ["separable.prefix"],
                            "improving": ["plural.noun", KEY], "mastered": ["gender.noun"]}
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
    assert (stats["practising"], stats["improving"], stats["mastered"]) == (1, 2, 1)


def test_at_b1_every_app_sees_what_it_saw(client, learners, notebook):
    mia, h = learner(learners, "B1")
    seed(notebook, mia)
    old = client.get("/v1/notebook/practice", headers=h | OLD).json()
    assert client.get("/v1/notebook/practice", headers=h | NEW).json() == old
    assert groups(old)["mastered"] == ["gender.noun", KEY]
    assert client.get("/v1/me/course", headers=h | NEW).json() == \
        client.get("/v1/me/course", headers=h | OLD).json()


def test_just_mastered_is_what_the_latest_review_mastered(client, learners, notebook):
    mia, h = learner(learners, "A1")
    talk(notebook, mia, NOW - timedelta(hours=1))
    seed(notebook, mia)
    # A pattern mastered weeks ago whose row was written again today.
    notebook.add_mistake(mia, "negation.nicht_kein", NOW - 40 * DAY, status="resolved",
                         clean_sessions=6, resolved_at=NOW - 20 * DAY,
                         updated_at=NOW - timedelta(minutes=20))
    new = client.get("/v1/notebook", headers=h | NEW).json()
    assert [p["key"] for p in new["just_mastered"]] == ["gender.noun"]
    old = client.get("/v1/notebook", headers=h | OLD).json()
    assert [p["key"] for p in old["just_mastered"]] == [KEY]
