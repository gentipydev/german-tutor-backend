"""The course of B1 (app/core/course.py): who gets it, and what it is made of. A unit that
was made up for the tests (tests/b1_unit.py) goes the server's part of the way: from its
file through the checks to every answer an app asks for, to the tutor's words and to what
counts after the call. The app goes on with it (its test/course/b1_unit_test.dart).

What the app of 2027-01-01 gets is in tests/test_app_of_build_16.py."""

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.api.routes.bootstrap import CATALOG_BEFORE_B1
from app.content.topics import capability
from app.core.config import get_settings
from app.core.course import (
    KNOWS,
    goes_out,
    has_course,
    heard_in_a_call,
    learns_rules,
    levels_of,
    more_for,
    shows_rules,
)
from app.grammar import checks
from app.learners.schemas import CefrLevel, Learner
from app.live.call import CallSpec
from app.live.unit_result import unit_result
from app.main import app
from app.pieces.catalog import catalog
from app.pieces.content import repo_cards, repo_topics
from app.pieces.service import Checker
from app.topics.content import topics as authored
from app.tutor.persona import instructions_for
from tests import b1_unit
from tests.b1_unit import RULE, STEP, UNIT, with_b1
from tests.conftest import APP_REPO, MemoryRecorder, bearer, make_token, settings
from tests.test_app_of_build_16 import APP, ROUTES

NOW = datetime.now(UTC)
DAY = timedelta(days=1)
NEW = {"X-Pieces": f"{APP['X-Pieces']},course_b1@1"}
EVERYBODY, NOBODY = "A0,A1,A2,B1", "A0,A1,A2"
HOUSING = "homeoffice"  # a discussion of B1


def switch(levels: str = NOBODY, early: str = "", admins: str = "") -> None:
    app.dependency_overrides[get_settings] = lambda: settings(
        live_voices="cedar,marin", course_levels=levels, course_levels_early=early,
        admin_user_ids=admins)


def someone(learners, level: str = "B1", **kw) -> tuple[UUID, dict]:
    who = uuid4()
    learners.rows[who] = Learner(id=who, display_name="Mia", level=CefrLevel(level), **kw)
    return who, bearer(make_token(who))


@pytest.fixture
def b1(client, topics, grammar_cards, monkeypatch):
    with_b1(topics, grammar_cards, monkeypatch)
    return client


# ---- The unit itself ---------------------------------------------------------------------

def checker() -> Checker:
    from app.brain.catalog import CATALOG

    return Checker(catalog=catalog(), patterns={k: p.min_level and p.min_level.value
                                                for k, p in CATALOG.items()},
                   cards=frozenset({RULE}),
                   lexicon={n: frozenset(a) for n, a in catalog().nouns().items()},
                   spelling=catalog().words())


def test_the_made_up_unit_passes_every_check():
    unit = b1_unit.unit()
    report = checker().topic(unit.fields, [
        {"id": p.id, "type": p.type, "v": p.v, "data": p.data, "optional": p.optional,
         "home": p.topic_id} for p in unit.pieces])
    assert report["errors"] == []
    card = b1_unit.card()
    report = checker().card(card.fields, [
        {"id": p.id, "type": p.type, "v": p.v, "data": p.data, "role": p.role,
         "home": p.topic_id} for p in card.pieces])
    assert report["errors"] == report["warnings"] == []
    for piece in b1_unit.practice():
        report = checker().piece(piece)
        assert report["errors"] == report["warnings"] == [], piece["id"]
    assert len(b1_unit.practice()) >= checks.ENOUGH


def test_it_has_its_place_on_the_path():
    """The path of every level in one row: the unit's rule comes after what it needs."""
    units = [checks.unit_of(t) for t in repo_topics()
             if t.content().format == "training" and t.fields["level"] <= "A2"]
    cards = {c.pattern_key for c in repo_cards()} - b1_unit.real_rules() | {RULE}
    report = checks.path_report((*b1_unit.path_to_a2(), b1_unit.step()), cards,
                                [*units, checks.unit_of(b1_unit.unit())])
    assert report.errors == ()


def test_the_apps_copy_of_it_is_what_the_server_answers():
    path = APP_REPO / b1_unit.FIXTURE
    if not path.exists():
        pytest.skip("the app's checkout isn't beside this one")
    assert path.read_text(encoding="utf-8") == b1_unit.for_the_app()


# ---- Who has it ----------------------------------------------------------------------------

def test_the_switch_has_three_states():
    mine, theirs = (Learner(id=uuid4(), level=CefrLevel.B1) for _ in range(2))
    off, on = settings(), settings(course_levels=EVERYBODY)
    early = settings(course_levels_early="B1", admin_user_ids=str(mine.id))
    assert [has_course(off, x) for x in (mine, theirs)] == [False, False]
    assert [has_course(early, x) for x in (mine, theirs)] == [True, False]
    assert [has_course(on, x) for x in (mine, theirs)] == [True, True]
    # Whatever it says, A0 to A2 learn the rules and B2 doesn't.
    for s in (off, early, on):
        for level in CefrLevel:
            if level != CefrLevel.B1:
                assert learns_rules(s, Learner(id=mine.id, level=level)) == (
                    level in (CefrLevel.A0, CefrLevel.A1, CefrLevel.A2))
    # Said twice, it is there once.
    both = settings(course_levels=EVERYBODY, course_levels_early="B1",
                    admin_user_ids=str(mine.id))
    assert levels_of(both, mine.id) == levels_of(on, mine.id)


def test_an_app_gets_it_once_it_says_so_and_a_switch_is_on():
    can, old = capability(NEW["X-Pieces"]), capability(APP["X-Pieces"])
    b1 = frozenset({CefrLevel.B1})
    for s, wanted in ((settings(), frozenset()), (settings(course_levels=EVERYBODY), b1),
                      (settings(course_levels_early="B1"), b1)):
        assert more_for(s, can) == wanted
        assert more_for(s, old) == more_for(s, None) == frozenset()
    assert goes_out("A2", frozenset()) and not goes_out("B1", frozenset())
    assert goes_out("B1", b1) and not goes_out("B2", b1)


# ---- What goes out -------------------------------------------------------------------------

def answers(client, headers, routes=ROUTES) -> dict[str, dict]:
    out = {}
    for route in routes:
        r = client.get(route, headers=headers)
        assert r.status_code == 200, (route, r.text)
        out[route] = {k: v for k, v in r.json().items() if k != "allowance"}
    return out


@pytest.mark.parametrize("level", ["A2", "B1", "B2"])
def test_with_the_switch_off_the_word_changes_nothing(b1, learners, level):
    """The unit may be live already: as long as the switch is off, the app that knows the
    course gets what every other app gets."""
    switch()
    _, who = someone(learners, level)
    assert answers(b1, who | NEW) == answers(b1, who | APP)


def test_with_it_on_the_unit_is_in_every_set(b1, learners):
    switch(EVERYBODY)
    _, who = someone(learners)
    old, new = answers(b1, who | APP), answers(b1, who | NEW)
    v3 = "/v1/content/topics?v=3"
    unit = new[v3]["topics"][-1]
    assert unit["id"] == UNIT and unit["format"] == "training" and len(unit["steps"]) == 16
    # Nothing else in it has changed: not one discussion, not one unit.
    assert new[v3]["topics"][:-1] == old[v3]["topics"]
    cards = new["/v1/content/grammar?v=2"]["cards"]
    assert cards[:-1] == old["/v1/content/grammar?v=2"]["cards"]
    assert cards[-1]["key"] == RULE and cards[-1]["level"] == "B1"
    assert len(cards[-1]["practice"]) == 14 and "scene" in cards[-1]
    path = new["/v1/content/path"]
    assert path["steps"][-1] == {k: STEP[k] for k in ("pattern", "level", "unit", "needs", "core")}
    assert path["steps"][:-1] == old["/v1/content/path"]["steps"]
    assert {e for e in path["exercises"] if e.startswith(UNIT)} == {
        p.id for p in b1_unit.unit().pieces if p.pattern_key and p.type != "grammar"}
    # Their own part of it, and the unit by itself.
    assert UNIT in [t["id"] for t in new["/v1/me/topics"]["topics"]]
    assert UNIT not in [t["id"] for t in old["/v1/me/topics"]["topics"]]
    assert b1.get(f"/v1/topics/{UNIT}", headers=who | NEW).status_code == 200
    assert b1.get(f"/v1/topics/{UNIT}", headers=who | APP).status_code == 404
    # The manifest and the start-up call say so, with the catalog as it is now.
    start = new[ROUTES[0]]
    assert start["content"] == new["/v1/content/manifest"]["sets"] != old[ROUTES[0]]["content"]
    assert start["content"]["topics.v3"] == new[v3]["version"]
    assert start["content"]["grammar.path"] == path["version"]
    assert start["catalog"]["hash"] == catalog().hash != CATALOG_BEFORE_B1
    assert old[ROUTES[0]]["catalog"]["hash"] == CATALOG_BEFORE_B1


def test_the_start_up_call_names_it_to_who_has_it(b1, learners):
    mine, me = someone(learners)
    _, other = someone(learners)
    levels = {"off": (), "early": ("", "B1", str(mine)), "on": (EVERYBODY,)}

    def named(who, header=NEW) -> list[str]:
        return b1.get("/v1/bootstrap", headers=who | header).json()["course"]["levels"]

    switch(*levels["off"])
    assert [named(me), named(other)] == [["A0", "A1", "A2"]] * 2
    switch(NOBODY, "B1", str(mine))
    assert named(me) == ["A0", "A1", "A2", "B1"] and named(other) == ["A0", "A1", "A2"]
    assert named(me, APP) == ["A0", "A1", "A2"]  # the app doesn't know it
    switch(EVERYBODY)
    assert named(me) == named(other) == ["A0", "A1", "A2", "B1"]
    assert named(me, APP) == ["A0", "A1", "A2"]


def test_what_a_phone_has_done_is_kept_when_the_switch_goes_off(b1, learners):
    """A result that was still on the phone isn't lost, and is there once it is on again."""
    switch()
    _, who = someone(learners)
    r = b1.post(f"/v1/topics/{UNIT}/progress", headers=who | NEW,
                json={"correct": 18, "total": 20})
    assert r.status_code == 200, r.text
    switch(EVERYBODY)
    [mine] = [t for t in b1.get("/v1/me/topics", headers=who | NEW).json()["topics"]
              if t["id"] == UNIT]
    assert mine["progress"]["best_correct"] == 18


# ---- The notebook and the review ---------------------------------------------------------------

def seed(notebook, who) -> None:
    """What the old count calls mastered: once by three clean calls of one evening, once
    before the learner came to B1. And a rule without a page that holds over days."""
    notebook.add_mistake(who, RULE, NOW - 5 * DAY, status="resolved", clean_sessions=3,
                         correct_uses=3, clean_uses=3, clean_days=1, occurrences=2, clean_after=2,
                         last_clean_at=NOW - DAY, slipped_at=NOW - 5 * DAY)
    notebook.add_mistake(who, "plural.noun", NOW - 40 * DAY, status="resolved",
                         clean_sessions=3, slipped_at=NOW - 40 * DAY)
    notebook.add_mistake(who, "mood.konjunktiv", NOW - 30 * DAY, status="resolved",
                         clean_sessions=4, clean_uses=9, clean_days=4, occurrences=1,
                         clean_after=1, last_clean_at=NOW - 2 * DAY, resolved_at=NOW - 2 * DAY)


def groups(body: dict) -> dict[str, list[str]]:
    return {name: sorted(p["key"] for p in body[name])
            for name in ("practising", "improving", "mastered")}


ALL_MASTERED = {"practising": [], "improving": [],
                "mastered": ["mood.konjunktiv", "plural.noun", RULE]}


def test_the_notebook_goes_by_the_evidence_where_the_course_is(b1, learners, notebook):
    came = {"level": NOW - 20 * DAY}
    who, me = someone(learners, edited_at=came)
    seed(notebook, who)
    for levels, header in ((NOBODY, NEW), (EVERYBODY, APP), (EVERYBODY, {})):
        switch(levels)
        body = b1.get("/v1/notebook/practice", headers=me | header).json()
        assert groups(body) == ALL_MASTERED
        assert "mastery" not in body["mastered"][0]
    switch(EVERYBODY)
    body = b1.get("/v1/notebook/practice", headers=me | NEW).json()
    # One evening isn't enough. What was mastered before they came to B1 stays, and the
    # rule without a page asks for no practice.
    assert groups(body) == {"practising": [], "improving": [RULE],
                            "mastered": ["mood.konjunktiv", "plural.noun"]}
    assert body["improving"][0]["mastery"]["days"] == 1
    # And so the review brings it back: the course's state names it.
    course = b1.get("/v1/me/course", headers=me | NEW).json()
    assert [p["key"] for p in course["patterns"]] == [RULE]
    assert b1.get("/v1/me/course", headers=me | APP).json()["patterns"] == []


def test_early_it_is_so_for_the_early_ones_alone(b1, learners, notebook):
    mine, me = someone(learners)
    yours, you = someone(learners)
    for who in (mine, yours):
        seed(notebook, who)
    switch(NOBODY, "B1", str(mine))
    assert groups(b1.get("/v1/notebook/practice", headers=you | NEW).json()) == ALL_MASTERED
    assert RULE in groups(b1.get("/v1/notebook/practice",
                                 headers=me | NEW).json())["improving"]


# ---- The tutor -----------------------------------------------------------------------------------

def told(level: str, can=(), unit=None) -> str:
    mia = Learner(id=uuid4(), display_name="Mia", level=CefrLevel(level))
    return instructions_for(mia, call=CallSpec.of(unit, unit is not None, can))


def test_the_tutor_speaks_of_the_grammar_page_where_there_is_one():
    page = '"Grammatik" (rules with exercises)'
    assert page in told("A2") and page not in told("B1")
    assert page in told("B1", can={"course_b1"}) and page not in told("B2", can={"course_b1"})
    assert shows_rules(CefrLevel.A0, ()) and not shows_rules(CefrLevel.B1, ("course_a2",))


def test_what_a_call_hears_of_the_course_is_the_learners_own():
    mine, theirs = (Learner(id=uuid4(), level=CefrLevel.B1) for _ in range(2))
    early = settings(course_levels_early="B1", admin_user_ids=str(mine.id))
    can = frozenset({"help", "course_b1"})
    assert heard_in_a_call(early, mine, can) == can
    assert heard_in_a_call(early, theirs, can) == {"help"}
    assert heard_in_a_call(settings(), mine, can) == {"help"}
    assert set(KNOWS.values()) == {"course_b1"}


def _started(client, who, query: str) -> str:
    MemoryRecorder.instances.clear()
    with client.websocket_connect(f"/v1/live{query}", headers=who) as ws:
        ws.receive_json()  # no upstream in tests: an error, then closed
    return MemoryRecorder.instances[0].start_event["session"]["instructions"]


def test_a_call_goes_by_the_switch_and_by_what_the_app_said(b1, learners):
    _, who = someone(learners)
    page = '"Grammatik" (rules with exercises)'
    switch(EVERYBODY)
    assert page in _started(b1, who, "?can=help,course_b1")
    assert page not in _started(b1, who, "?can=help")
    switch()
    assert page not in _started(b1, who, "?can=help,course_b1")


def test_a_role_play_of_b1_has_something_at_stake():
    unit = b1_unit.live_unit().topic
    text = told("B1", unit=unit)
    assert "with a will of your own" in text and "two or three sentences at a time" in text
    assert "speak slowly and simply" not in text and "Klasse!" not in text.split("ROLE PLAY")[-1]
    # Whoever is at A2 yet gets the help of their own level in it.
    beginner = told("A2", unit=unit)
    assert "speak slowly and simply" in beginner and "with a will of your own" not in beginner
    # And a unit of A2 is held as ever, for everyone.
    a2 = next(t for t in authored() if t.id == "wohnung")
    for level in ("A2", "B1", "C1"):
        assert "speak slowly and simply" in told(level, unit=a2)
        assert "with a will of your own" not in told(level, unit=a2)
    # Nothing in one of B1 may be taken for advice, whoever speaks it.
    rule = "Never make up an amount of money, a deadline or a rule of law"
    assert all(rule in told(level, unit=unit) for level in ("A2", "B1", "C1"))
    assert all(rule not in told(level, unit=a2) for level in ("A2", "B1", "C1"))


def test_at_b1_ones_own_words_count_after_the_call():
    unit = b1_unit.live_unit().topic
    said = ["Guten Tag, ich bringe Ihr Zelt zurück. Am Morgen war das Zelt leider nass.",
            "Was schlagen Sie denn vor?", "Das Geld hätte ich lieber zurück."]
    found = unit_result(unit, said, 90)
    assert found["turns"] == 3 and found["done"]
    assert "Ich hätte lieber das Geld zurück." in found["used"]
    assert unit_result(unit, ["Ich nehme lieber ein neues Zelt."], 90)["used"] == []
    # A2 goes on counting its phrases word for word.
    a2 = next(t for t in authored() if t.id == "wohnung")
    mine = ["Die Miete, wie hoch ist die?", "Ich suche etwas."]
    assert unit_result(a2, mine, 90)["used"] == []


def test_the_apps_that_say_the_word_are_named_once():
    """The word in `X-Pieces` and the one in a call's `?can=` are one and the same."""
    for level, word in KNOWS.items():
        assert word == f"course_{level.value.lower()}"
        assert json.dumps(word) == f'"{word}"'
