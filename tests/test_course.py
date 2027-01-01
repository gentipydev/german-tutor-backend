"""Themen as a course (2026-12-17, phase 1): the A0–A2 topics as
units (their place, mission, ids, new steps), the three content sets and who
gets which, a go's total, the stations, the switches, a finished topic's
words in the notebook, and the level's new source."""

import asyncio
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.brain.catalog import CATALOG, DRAFTS
from app.brain.memory import WordMemory
from app.content.topics import FORMATS_V2, body_of, course_body_of, served
from app.grammar import drafts
from app.learners.schemas import CefrLevel, Learner, LearnerPatch, LevelSource
from app.topics import repository as repo
from app.topics import stations
from app.topics.content import topics
from app.topics.schemas import (
    CLASSIC_KINDS,
    COURSE_KINDS,
    LISTENING_EXERCISES,
    DialogueStep,
    HearBuildStep,
    HearPickStep,
    HearWordStep,
    TopicContent,
    WordsStep,
)
from tests.conftest import bearer, make_token, settings

TOPICS = topics()
UNITS = [t for t in TOPICS if t.course is not None]
OTHERS = [t for t in TOPICS if t.course is None]
# A unit that waits for approval is held to what each unit has to be, as well.
EACH = [*UNITS, *(t.content() for t in drafts.units())]
BY_ID = {t.id: t for t in TOPICS}
MIGRATIONS = Path(__file__).parents[1] / "supabase/migrations"
SCHEMA = MIGRATIONS / "20261217100000_course_schema.sql"
CONTENT = MIGRATIONS / "20261217110000_course_content.sql"
# In the past: a time ahead of the server's counts as now.
AT = datetime(2026, 12, 16, 9, tzinfo=UTC)


def learner(learners, level: str = "A1"):
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, display_name="Mia", level=CefrLevel(level))
    return sub, bearer(make_token(sub))


def sql(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


# ---- The units -----------------------------------------------------------------------------

def test_the_course_has_eight_units_a_level_up_to_a2_in_order():
    levels = [t.level.value for t in UNITS]
    # (B1's come after them, one by one: tests/test_course_after_a2.py.)
    assert levels[:24] == ["A0"] * 8 + ["A1"] * 8 + ["A2"] * 8 and set(levels[24:]) <= {"B1"}
    assert all(t.format == "prepare" for t in OTHERS) and len(OTHERS) == 32
    for level in ("A0", "A1", "A2", "B1"):
        units = [t.course.unit for t in UNITS if t.level.value == level]
        assert units == list(range(1, len(units) + 1))


@pytest.mark.parametrize("topic", EACH, ids=lambda t: t.id)
def test_a_units_steps_in_order(topic):
    kinds = [s.kind for s in topic.steps]
    assert kinds[:3] == ["words", "listen", "dialogue"]
    rest = kinds[3:-1] if kinds[-1] == "grammar" else kinds[3:]
    assert set(rest) <= {"gap", "build", "article", "match"} | LISTENING_EXERCISES
    listening = [k for k in rest if k in LISTENING_EXERCISES]
    # Two or three listening exercises among the others; A0 picks a word's
    # drawing, the others build a line.
    assert len(listening) == (3 if topic.level.value >= "A2" else 2)
    assert ("hear_word" in listening) == (topic.level.value == "A0")
    assert ("hear_build" in listening) == (topic.level.value != "A0")
    assert "hear_pick" in listening


@pytest.mark.parametrize("topic", EACH, ids=lambda t: t.id)
def test_every_word_and_line_has_its_id_for_its_recording(topic):
    (words,) = [s for s in topic.steps if isinstance(s, WordsStep)]
    (dialogue,) = [s for s in topic.steps if isinstance(s, DialogueStep)]
    ids = [w.id for w in words.words]
    assert all(ids) and len(set(ids)) == len(ids)
    assert [line.id for line in dialogue.lines] == [
        f"l{i}" for i in range(1, len(dialogue.lines) + 1)]
    for w in words.words:
        # Read out with its article: "die Kasse".
        assert w.full == (f"{w.article} {w.de}" if w.article else w.de)
    for line in dialogue.lines:
        assert line.said and line.said_en


def test_the_course_has_184_words_and_208_lines_to_record():
    assert sum(len(t.words) for t in UNITS) == 184
    assert sum(len(t.lines) for t in UNITS) == 208


@pytest.mark.parametrize("topic", EACH, ids=lambda t: t.id)
def test_its_listening_exercises_are_its_own_lines_and_words(topic):
    lines = {line.id: line for line in topic.lines}
    words = {w.id: w for w in topic.words}
    for step in topic.steps:
        match step:
            case HearPickStep():
                assert step.options[0] == lines[step.line].said
                assert step.en == lines[step.line].said_en
                for other in step.options[1:]:
                    assert other[0].isupper() and other[-1] in ".?!", other
            case HearBuildStep():
                assert step.built == lines[step.line].said
                # A tile has a capital where it starts a sentence (or is a
                # noun or a name): the first one, if nothing or a whole
                # sentence comes before it.
                before = step.sentence.split("___", 1)[0].rstrip()
                starts = before == "" or before[-1] in ".?!"
                assert step.tiles[0][0].isupper() == starts, step
                assert all(len(t) <= 18 for t in step.tiles), step
            case HearWordStep():
                assert all(words[i].pos == "noun" for i in step.options), step
                assert len({words[i].drawing for i in step.options}) == 3


@pytest.mark.parametrize("topic", EACH, ids=lambda t: t.id)
def test_its_grammar_card_is_a_pattern_of_the_catalog(topic):
    if topic.grammar is None:
        # Most A0 units have none: nothing fits yet.
        assert topic.level.value == "A0"
        return
    assert (CATALOG | DRAFTS)[topic.grammar].min_level in (
        (CefrLevel.B1,) if topic.level == CefrLevel.B1 else (CefrLevel.A1, CefrLevel.A2))
    assert topic.steps[-1].kind == "grammar"


def test_seven_a0_units_have_no_card_and_no_pattern_twice():
    patterns = [t.grammar for t in UNITS if t.grammar]
    assert len(patterns) == len(set(patterns)) == 17
    assert [t.id for t in UNITS if t.grammar is None] == [
        "hallo", "cafe", "zahlen", "deutschkurs", "uhrzeit", "wetter", "adresse"]


@pytest.mark.parametrize("topic", EACH, ids=lambda t: t.id)
def test_its_mission(topic):
    m = topic.course.mission
    # Who the tutor plays, for "Emma als Kellnerin": a noun, no article.
    for form in (m.role.m, m.role.f):
        assert form[0].isupper() and not re.match(r"(der|die|das|ein|eine) ", form), form
    # The scene, in one or two sentences the tutor says: it starts the same
    # for both tutors and never names a learner.
    for said in (m.opening.m, m.opening.f):
        assert said.startswith("Wir spielen: ") and said[-1] == ".", said
        assert len(said.split()) <= 16, said
    if m.role.m != m.role.f and m.opening.m != m.opening.f:
        assert m.role.f.split()[0][:4] in m.opening.f or m.role.f in m.opening.f
    assert m.situation.de.startswith("Du ") and m.situation.de[-1] == "."
    assert m.situation.en.startswith("You")
    assert len(m.phrases) == 3
    for p in m.phrases:
        assert p.de[0].isupper() and p.de[-1] in ".?!…", p
        assert p.en and '"' not in p.de
        # Short enough to say in one breath.
        assert len(p.de.split()) <= 7, p


@pytest.mark.parametrize("topic", EACH, ids=lambda t: t.id)
def test_a_mission_phrase_is_something_the_unit_teaches(topic):
    # Each phrase is built on something the unit teaches: every word of it
    # (of three letters or more) but at most one is in the unit's dialogue,
    # exercises or words.
    said = " ".join(
        [line.said for line in topic.lines]
        + [c.de for line in topic.lines for c in (line.choices or [])]
        + [getattr(s, "sentence", "") for s in topic.steps]
        + [t for s in topic.steps for t in getattr(s, "tiles", [])]
        + [w.de for w in topic.words]).lower()
    for p in topic.course.mission.phrases:
        words = [w for w in re.findall(r"[a-zäöüß]+", p.de.lower()) if len(w) >= 3]
        assert words and sum(w not in said for w in words) <= 1, p.de


def test_a_unit_needs_its_ids_and_a_preparation_is_no_unit():
    cafe = BY_ID["cafe"].model_dump(mode="json")
    del cafe["steps"][0]["words"][0]["id"]
    with pytest.raises(ValidationError, match="all have their ids"):
        TopicContent.model_validate(cafe)
    prepared = OTHERS[0].model_dump(mode="json")
    prepared["course"] = BY_ID["cafe"].course.model_dump(mode="json")
    with pytest.raises(ValidationError, match="only a training"):
        TopicContent.model_validate(prepared)


def test_a_listening_exercise_must_say_its_line():
    cafe = BY_ID["cafe"].model_dump(mode="json")
    pick = next(s for s in cafe["steps"] if s["kind"] == "hear_pick")
    pick["options"][0] = "Mit Zucker?"
    pick["options"][1] = "Mit Milch?"
    with pytest.raises(ValidationError, match="first text is the line's"):
        TopicContent.model_validate(cafe)
    baecker = BY_ID["baecker"].model_dump(mode="json")
    build = next(s for s in baecker["steps"] if s["kind"] == "hear_build")
    build["tiles"] = list(reversed(build["tiles"]))
    with pytest.raises(ValidationError, match="built, it is the line"):
        TopicContent.model_validate(baecker)


def test_a_topic_from_before_the_course_still_reads():
    # The rows of round two: no ids, no course, the classic kinds alone.
    old = BY_ID["baecker"].model_dump(mode="json", exclude={"course"})
    old["steps"] = [s for s in old["steps"] if s["kind"] in CLASSIC_KINDS]
    for w in old["steps"][0]["words"]:
        del w["id"]
    for line in old["steps"][1]["lines"]:
        del line["id"]
    read = TopicContent.model_validate(old)
    assert read.course is None and read.questions == read.classic_questions == 14


# ---- Who gets which content -------------------------------------------------------------------

def test_the_older_sets_hold_the_classic_kinds_with_their_counts():
    for body in (served(TOPICS), served(TOPICS, FORMATS_V2)):
        for t in body:
            kinds = [s.kind for s in t.steps]
            assert set(kinds) <= CLASSIC_KINDS, t.id
            assert t.step_count == len(kinds)
            assert t.questions == BY_ID[t.id].classic_questions
            assert "course" not in t.model_dump()
    v2 = {t.id: t for t in served(TOPICS, FORMATS_V2)}
    # What an app from before the course has always had: 5, 9 and 10 steps.
    assert [(v2[i].step_count, v2[i].questions) for i in ("cafe", "baecker", "arzt")] == [
        (5, 7), (9, 14), (10, 15)]
    # The preparations are whole in every set that has them.
    for t in OTHERS:
        assert v2[t.id].steps == t.steps and v2[t.id].questions == t.questions


def test_the_course_set_is_everything(client):
    r = client.get("/v1/content/topics?v=3", headers=bearer())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body == course_body_of(TOPICS).model_dump(mode="json")
    assert r.headers["etag"] == f'"{body["version"]}"'
    by_id = {t["id"]: t for t in body["topics"]}
    assert len(by_id) == 56
    cafe = by_id["cafe"]
    assert [s["kind"] for s in cafe["steps"]] == [
        "words", "listen", "dialogue", "hear_word", "article", "match", "gap", "hear_pick"]
    assert (cafe["step_count"], cafe["questions"]) == (8, 9)
    assert cafe["course"]["unit"] == 2
    assert cafe["course"]["mission"]["role"] == {"m": "Kellner", "f": "Kellnerin",
                                                 "en": "waiter"}
    assert cafe["steps"][0]["words"][0]["id"] == "kaffee"
    assert by_id["homeoffice"]["course"] is None
    again = client.get("/v1/content/topics?v=3",
                       headers=bearer() | {"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304


def test_the_three_sets_have_their_own_versions(client):
    sets = client.get("/v1/content/manifest", headers=bearer()).json()["sets"]
    # (And the grammar cards since the course's phase 4: tests/test_grammar.py.)
    assert set(sets) == {"topics", "topics.v2", "topics.v3", "grammar"}
    assert len(set(sets.values())) == 4
    assert sets["topics.v2"] == body_of(TOPICS, FORMATS_V2).version
    assert sets["topics.v3"] == course_body_of(TOPICS).version


def test_the_older_routes_show_a_unit_in_the_classic_kinds(client, learners):
    _, h = learner(learners)
    one = client.get("/v1/topics/arzt", headers=h).json()
    assert {s["kind"] for s in one["steps"]} <= CLASSIC_KINDS
    assert (one["step_count"], one["questions"]) == (10, 15)
    listed = {t["id"]: t for t in client.get("/v1/topics", headers=h).json()["topics"]}
    assert (listed["arzt"]["step_count"], listed["arzt"]["questions"]) == (10, 15)


# ---- A go's total ------------------------------------------------------------------------------

@pytest.mark.parametrize(("topic", "total", "ok"), [
    ("arzt", 15, True),    # an app from before the course
    ("arzt", 18, True),    # the whole unit
    ("arzt", 16, True),    # a unit some of whose sound the app doesn't have
    ("arzt", 14, False), ("arzt", 19, False),
    ("homeoffice", BY_ID["homeoffice"].questions, True),
    ("homeoffice", BY_ID["homeoffice"].questions - 1, False),
])
def test_a_gos_total_is_the_classic_count_to_the_whole_count(client, learners, topic,
                                                             total, ok):
    _, h = learner(learners)
    r = client.post(f"/v1/topics/{topic}/progress", headers=h,
                    json={"correct": 3, "total": total})
    assert r.status_code == (200 if ok else 422), r.text


def test_the_best_is_by_share_whatever_the_totals(client, learners):
    _, h = learner(learners)
    client.post("/v1/topics/arzt/progress", headers=h, json={"correct": 12, "total": 15})
    worse = client.post("/v1/topics/arzt/progress", headers=h,
                        json={"correct": 13, "total": 18}).json()
    assert worse["improved"] is False  # 13/18 < 12/15
    assert (worse["progress"]["best_correct"], worse["progress"]["best_total"]) == (12, 15)
    better = client.post("/v1/topics/arzt/progress", headers=h,
                         json={"correct": 17, "total": 18}).json()
    assert better["improved"] is True
    assert (better["progress"]["best_correct"], better["progress"]["best_total"]) == (17, 18)


# ---- Stations ----------------------------------------------------------------------------------

def test_each_topics_stations_in_order():
    assert stations.stations_of(BY_ID["cafe"]) == [
        "words", "listen", "dialogue", "exercises", "probe", "sprechzeit"]
    assert stations.stations_of(BY_ID["baecker"]) == [
        "words", "listen", "dialogue", "exercises", "grammar", "probe", "sprechzeit"]
    assert stations.stations_of(BY_ID["homeoffice"]) == [
        "reading", "expressions", "exercises", "argue"]
    for t in TOPICS:
        assert {stations.STATION_OF[s.kind] for s in t.steps} <= set(stations.STATIONS)
    assert set(stations.STATION_OF) == CLASSIC_KINDS | COURSE_KINDS


def test_a_station_done_is_kept_and_comes_back_with_the_topics(client, learners):
    _, h = learner(learners)
    r = client.post("/v1/topics/cafe/stations", headers=h,
                    json={"station": "words", "at": AT.isoformat()})
    assert r.status_code == 200, r.text
    assert r.json() == {"station": "words", "first_done_at": "2026-12-16T09:00:00Z",
                        "done_at": "2026-12-16T09:00:00Z", "times": 1}
    mine = {t["id"]: t for t in client.get("/v1/me/topics", headers=h).json()["topics"]}
    assert mine["cafe"]["stations"] == {"words": "2026-12-16T09:00:00Z"}
    assert mine["cafe"]["progress"] is None
    assert mine["hallo"]["stations"] == {}


def test_the_latest_time_wins_and_the_first_stays(client, learners):
    _, h = learner(learners)
    later, earlier = AT + timedelta(hours=2), AT - timedelta(hours=5)
    for at in (AT, later, earlier):
        r = client.post("/v1/topics/cafe/stations", headers=h,
                        json={"station": "dialogue", "at": at.isoformat()})
    body = r.json()
    assert body["times"] == 3
    assert body["first_done_at"] == "2026-12-16T04:00:00Z"
    assert body["done_at"] == "2026-12-16T11:00:00Z"


def test_a_time_ahead_of_the_servers_counts_as_now(client, learners):
    _, h = learner(learners)
    ahead = datetime.now(UTC) + timedelta(days=3)
    body = client.post("/v1/topics/cafe/stations", headers=h,
                       json={"station": "words", "at": ahead.isoformat()}).json()
    assert datetime.fromisoformat(body["done_at"]) <= datetime.now(UTC)
    without = client.post("/v1/topics/cafe/stations", headers=h,
                          json={"station": "listen"}).json()
    assert datetime.fromisoformat(without["done_at"]) <= datetime.now(UTC)


def test_with_a_key_a_station_counts_once(client, learners, topics):
    sub, h = learner(learners)
    body = {"station": "exercises", "at": AT.isoformat()}
    keyed = h | {"Idempotency-Key": "station-key-0001"}
    first = client.post("/v1/topics/cafe/stations", headers=keyed, json=body)
    again = client.post("/v1/topics/cafe/stations", headers=keyed, json=body)
    assert first.json() == again.json() and again.json()["times"] == 1
    assert again.headers.get("Idempotent-Replayed") == "true"
    assert topics.station_rows[(sub, "cafe", "exercises")].times == 1
    other = client.post("/v1/topics/cafe/stations", headers=keyed,
                        json={"station": "words"})
    assert other.status_code == 422  # the key stood for another request


@pytest.mark.parametrize(("topic", "station"), [
    ("cafe", "sprechzeit"),   # the server marks it itself
    ("cafe", "grammar"),      # this unit has no card
    ("cafe", "argue"),        # a preparation's
    ("homeoffice", "words"),  # a training's
    ("cafe", "pause"),        # no such station
])
def test_only_the_topics_own_reportable_stations(client, learners, topics, topic, station):
    _, h = learner(learners)
    r = client.post(f"/v1/topics/{topic}/stations", headers=h, json={"station": station})
    assert r.status_code == 422, r.text
    assert topics.station_rows == {}


def test_a_station_of_no_topic_is_not_found_and_needs_a_token(client, learners):
    _, h = learner(learners)
    assert client.post("/v1/topics/nope/stations", headers=h,
                       json={"station": "words"}).status_code == 404
    assert client.post("/v1/topics/cafe/stations",
                       json={"station": "words"}).status_code == 401
    assert client.post("/v1/topics/cafe/stations", headers=h,
                       json={"station": "words", "x": 1}).status_code == 422


def test_stations_are_the_learners_own(client, learners):
    _, mia = learner(learners)
    _, ben = learner(learners)
    client.post("/v1/topics/cafe/stations", headers=mia, json={"station": "words"})
    bens = {t["id"]: t for t in client.get("/v1/me/topics", headers=ben).json()["topics"]}
    assert bens["cafe"]["stations"] == {}


def test_a_training_done_before_the_course_counts_three_stations(client, learners):
    # What a learner did before stays done: a result stands for the words,
    # the dialogue and the exercises (not for what the unit gained since).
    _, h = learner(learners)
    done = client.post("/v1/topics/baecker/progress", headers=h,
                       json={"correct": 11, "total": 14}).json()["progress"]
    mine = {t["id"]: t for t in client.get("/v1/me/topics", headers=h).json()["topics"]}
    assert mine["baecker"]["stations"] == dict.fromkeys(
        ("words", "dialogue", "exercises"), done["first_done_at"])
    # A station reported since replaces what the result stood for.
    client.post("/v1/topics/baecker/stations", headers=h,
                json={"station": "words", "at": AT.isoformat()})
    mine = {t["id"]: t for t in client.get("/v1/me/topics", headers=h).json()["topics"]}
    assert mine["baecker"]["stations"]["words"] == "2026-12-16T09:00:00Z"
    assert list(mine["baecker"]["stations"]) == ["words", "dialogue", "exercises"]


def test_a_preparations_result_stands_for_no_station(client, learners):
    # B1–C2: finished means every station done, none skipped; a result alone
    # doesn't say so (the ones from before the course are the migration's).
    _, h = learner(learners, "B1")
    total = BY_ID["homeoffice"].questions
    client.post("/v1/topics/homeoffice/progress", headers=h,
                json={"correct": 2, "total": total})
    mine = {t["id"]: t for t in client.get("/v1/me/topics", headers=h).json()["topics"]}
    assert mine["homeoffice"]["stations"] == {}
    for station in ("reading", "expressions", "exercises", "argue"):
        assert client.post("/v1/topics/homeoffice/stations", headers=h,
                           json={"station": station}).status_code == 200
    mine = {t["id"]: t for t in client.get("/v1/me/topics", headers=h).json()["topics"]}
    assert list(mine["homeoffice"]["stations"]) == ["reading", "expressions", "exercises",
                                                    "argue"]


def test_the_station_statements_name_the_learner():
    who = uuid4()
    read = sql(repo.stations_statement(who))
    assert read.startswith("SELECT ") and "learner_id = %(learner_id_1)s::UUID" in read
    stmt = repo.station_done_statement(who, "cafe", "words", AT)
    write = sql(stmt)
    assert write.startswith("INSERT INTO learner_station_progress")
    assert "ON CONFLICT (learner_id, topic_id, station) DO UPDATE" in write
    assert "least(learner_station_progress.first_done_at, excluded.first_done_at)" in write
    assert "greatest(learner_station_progress.done_at, excluded.done_at)" in write
    assert stmt.compile().params["learner_id"] == who


# ---- The switches ------------------------------------------------------------------------------

def test_the_switches_default_and_read_comma_lists():
    # The course is the beginners'; the 10 minutes a week are everyone's.
    assert settings().course_levels == [CefrLevel.A0, CefrLevel.A1, CefrLevel.A2]
    assert settings().call_limit_levels == list(CefrLevel)
    s = settings(course_levels="a0, A1,A1", call_limit_levels="")
    assert s.course_levels == [CefrLevel.A0, CefrLevel.A1] and s.call_limit_levels == []
    with pytest.raises(ValidationError):
        settings(course_levels="A0,Z9")


def test_empty_switches_reach_the_app_as_empty_lists(client):
    from app.core.config import get_settings
    from app.main import app

    app.dependency_overrides[get_settings] = lambda: settings(
        live_voices="cedar,marin", course_levels="", call_limit_levels="B1")
    body = client.get("/v1/bootstrap", headers=bearer()).json()
    assert body["course"] == {"levels": [], "limit_levels": ["B1"]}


# ---- A finished topic's words in the notebook ------------------------------------------------

def test_finishing_a_topic_puts_its_words_into_the_notebook_once(client, learners,
                                                                 memories):
    sub, h = learner(learners)
    client.post("/v1/topics/supermarkt/progress", headers=h,
                json={"correct": 9, "total": 14})
    mine = memories.words[sub]
    assert len(mine) == 8
    kasse = mine[("kasse", "noun")]
    assert (kasse.lemma, kasse.article, kasse.gloss, kasse.source, kasse.topic_id,
            kasse.saved_at, kasse.times_seen) == (
        "Kasse", "die", "checkout, till", "topic", "supermarkt", None, 0)
    before = dict(mine)
    client.post("/v1/topics/supermarkt/progress", headers=h,
                json={"correct": 12, "total": 14})
    assert memories.words[sub] == before  # again: nothing twice


def test_a_word_already_there_keeps_its_history_and_gains_the_topic(client, learners,
                                                                    memories):
    sub, h = learner(learners)
    met = datetime(2026, 12, 1, tzinfo=UTC)
    memories.words[sub] = {
        ("milch", "noun"): WordMemory(lemma="Milch", pos="noun", article=None, gloss=None,
                                      source="saved", saved_at=met, last_seen_at=met)}
    client.post("/v1/topics/supermarkt/progress", headers=h,
                json={"correct": 9, "total": 14})
    milch = memories.words[sub][("milch", "noun")]
    assert (milch.source, milch.saved_at, milch.last_seen_at) == ("saved", met, met)
    assert (milch.topic_id, milch.article, milch.gloss) == ("supermarkt", "die", "milk")
    # Another topic with the same word: the first one stays.
    client.post("/v1/topics/cafe/progress", headers=h, json={"correct": 5, "total": 7})
    assert memories.words[sub][("milch", "noun")].topic_id == "supermarkt"


def test_the_words_are_only_the_finishers(client, learners, memories):
    mia, h = learner(learners)
    ben, _ = learner(learners)
    client.post("/v1/topics/cafe/progress", headers=h, json={"correct": 5, "total": 7})
    assert len(memories.words[mia]) == 6 and ben not in memories.words


def test_a_refused_score_adds_no_words(client, learners, memories):
    sub, h = learner(learners)
    assert client.post("/v1/topics/cafe/progress", headers=h,
                       json={"correct": 5, "total": 99}).status_code == 422
    assert sub not in memories.words


def test_a_preparations_expressions_come_as_phrases(client, learners, memories):
    sub, h = learner(learners, "B1")
    topic = BY_ID["homeoffice"]
    client.post("/v1/topics/homeoffice/progress", headers=h,
                json={"correct": 4, "total": topic.questions})
    mine = memories.words[sub]
    assert {w.lemma for w in mine.values()} == {e.de for e in topic.expressions}
    assert {w.pos for w in mine.values()} == {"phrase"}


def test_the_tutor_remembers_words_from_conversations_not_from_topics(client, learners,
                                                                      memories):
    sub, h = learner(learners)
    met = datetime(2026, 12, 1, tzinfo=UTC)
    memories.words[sub] = {
        ("rad", "noun"): WordMemory(lemma="Rad", pos="noun", source="taught",
                                    last_seen_at=met)}
    client.post("/v1/topics/cafe/progress", headers=h, json={"correct": 5, "total": 7})
    remembered = asyncio.run(memories.load(sub))
    assert [w.lemma for w in remembered.words] == ["Rad"]


def test_the_topic_words_statement_is_theirs_and_only_fills_gaps():
    who = uuid4()
    words = repo.topic_words(BY_ID["supermarkt"].keepable)
    stmt = repo.topic_words_statement(who, "supermarkt", words, AT)
    text = sql(stmt)
    assert text.startswith("INSERT INTO learner_words")
    assert "ON CONFLICT (learner_id, lemma_key, pos) DO UPDATE SET" in text
    updated = text.split("DO UPDATE SET", 1)[1]
    assert "topic_id = coalesce(learner_words.topic_id, excluded.topic_id)" in updated
    # Never its source, its dates, its count or whether it was kept.
    for column in ("source", "saved_at", "times_seen", "last_seen_at", "first_seen_at"):
        assert f"{column} =" not in updated, column
    params = stmt.compile().params
    assert {v for k, v in params.items() if k.startswith("learner_id")} == {who}
    assert {v for k, v in params.items() if k.startswith("source")} == {"topic"}


def test_the_tutors_memory_reads_leave_topic_only_words_out():
    from app.brain.repository import from_conversations

    text = sql(from_conversations())
    assert "learner_words.source != " in text and "learner_words.times_seen > " in text


def test_the_notebook_names_a_words_topic(client, learners, notebook):
    sub, h = learner(learners)
    notebook.add_word(sub, "Kasse", AT, article="die", gloss="checkout", source="topic",
                      times_seen=0, topic_id="supermarkt")
    notebook.add_word(sub, "Milch", AT - timedelta(days=1), article="die", source="saved",
                      saved_at=AT, topic_id="supermarkt")
    notebook.add_word(sub, "Rad", AT - timedelta(days=2), article="das", source="taught")
    notebook.add_word(sub, "Zug", AT - timedelta(days=3), source="topic", topic_id="gone")
    items = client.get("/v1/notebook/words", headers=h).json()["items"]
    assert [(w["lemma"], w["source"], w["topic_id"], w["topic_title"]) for w in items] == [
        ("Kasse", "topic", "supermarkt", "Im Supermarkt"),
        ("Milch", "saved", "supermarkt", "Im Supermarkt"),
        ("Rad", "taught", None, None),
        ("Zug", "topic", None, None),  # a topic that is gone
    ]
    assert items[0]["saved"] is False and items[1]["saved"] is True


# ---- The level's source ------------------------------------------------------------------------

def test_a_level_from_the_courses_check_says_so(client, learners):
    sub, h = learner(learners, "A0")
    r = client.patch("/v1/me", headers=h, json={"level": "A1", "level_source": "course"})
    assert r.status_code == 200, r.text
    assert (r.json()["level"], r.json()["level_source"]) == ("A1", "course")
    # A level set by hand afterwards is the learner's own word again.
    r = client.patch("/v1/me", headers=h, json={"level": "A2"})
    assert r.json()["level_source"] == "self_reported"


# (`tutor` goes with a suggestion they took: tests/level_offer/test_answers.py.)
@pytest.mark.parametrize("body", [{"level_source": "course"},
                                  {"level": "A1", "level_source": "tutor"},
                                  {"level": "A1", "level_source": "placement"}])
def test_only_the_course_may_be_named_and_only_with_a_level(client, learners, body):
    _, h = learner(learners)
    assert client.patch("/v1/me", headers=h, json=body).status_code == 422


def test_an_older_course_level_loses_to_a_later_edit():
    now = datetime(2026, 12, 17, 12, tzinfo=UTC)
    mia = Learner(id=uuid4(), level=CefrLevel.A0)
    by_hand = LearnerPatch(level=CefrLevel.B1).apply(mia, now, now)
    late = LearnerPatch(level=CefrLevel.A1, level_source="course").apply(
        by_hand, now + timedelta(minutes=1), now - timedelta(hours=1))
    assert (late.level, late.level_source) == (CefrLevel.B1, LevelSource.SELF_REPORTED)


# ---- The migrations ----------------------------------------------------------------------------

def test_the_schema_migration_only_adds_and_keeps_the_tables_to_the_backend():
    text = SCHEMA.read_text(encoding="utf-8")
    body = "\n".join(line for line in text.splitlines() if not line.startswith("--")).lower()
    for word in ("drop table", "drop column", "truncate", "grant ", "create policy",
                 "delete from"):
        assert word not in body, word
    assert "enable row level security" in body
    assert "revoke all on table public.learner_station_progress from anon, authenticated" in body
    # Its stations are the code's.
    listed = re.search(r"station in \(([^)]*)\)", body, re.S).group(1)
    assert set(re.findall(r"'(\w+)'", listed)) == set(stations.STATIONS)
    assert "'topic'" in body and "'course'" in body
    # Every way back is written down.
    assert "Way back" in text and "20261217100000" in text


def test_the_content_migration_widens_the_kinds_to_the_codes():
    text = CONTENT.read_text(encoding="utf-8")
    listed = re.search(r"check \(kind in \(([^)]*)\)\)", text, re.S).group(1)
    assert set(re.findall(r"'(\w+)'", listed)) == CLASSIC_KINDS | COURSE_KINDS
    assert "Way back" in text and "20261217110000" in text
    # The schema comes first: it is the earlier migration.
    assert SCHEMA.name < CONTENT.name
