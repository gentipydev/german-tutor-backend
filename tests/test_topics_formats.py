"""Round 2: two formats. Trainings (A0–A2) and preparations for a
conversation ("Gespräch vorbereiten", B1–C2): what each step kind holds,
which set of the content serves which app, and "Merken" for an expression."""

import copy

import pytest
from pydantic import ValidationError

from app.content.topics import FORMATS_V1, FORMATS_V2, body_of, served
from app.topics.content import topics
from app.pieces.live import build
from app.topics.schemas import ArguePoint, ArgueStep, TopicContent, Word
from tests.conftest import bearer
from tests.prepared_topic import PREPARED, prepared


def with_prepared(store) -> None:
    store.authored.append(PREPARED)


# ---- What each kind holds -------------------------------------------------------------

def test_the_format_is_its_steps():
    assert PREPARED.format == "prepare" and PREPARED.questions == 2 + 1 + 1 + 5
    # (B1 has both: a unit of its course is a training, what there is to discuss isn't.)
    assert {t.format for t in topics() if t.level.value <= "A2"} == {"training"}
    assert {t.format for t in topics() if t.level.value > "B1"} == {"prepare"}
    assert {(t.format, t.course is None) for t in topics()} == {
        ("training", False), ("prepare", True)}
    with pytest.raises(ValidationError, match="other format"):
        TopicContent.model_validate(prepared(format="training"))


def test_a_preparation_reads_then_expressions_then_exercises_then_arguments():
    steps = prepared()["steps"]
    for broken in (
        [steps[1], steps[0], *steps[2:]],  # the expressions first
        [*steps[:2], steps[4]],  # no exercise between
        [*steps[:4]],  # no arguments at the end
        [*steps[:2], {"kind": "article", "noun": "Büro", "article": "das",
                      "en": "the office"}, steps[4]],  # a training's exercise
    ):
        with pytest.raises(ValidationError):
            TopicContent.model_validate(prepared(steps=broken))


def test_an_argument_point_says_the_same_after_its_connector():
    ArguePoint(id="a", de="Man spart den Weg zur Arbeit.",
               after="spart man den Weg zur Arbeit.")
    with pytest.raises(ValidationError, match="same words"):
        ArguePoint(id="a", de="Man spart den Weg zur Arbeit.",
                   after="spart man die Zeit.")
    with pytest.raises(ValidationError, match="goes on a sentence"):
        ArguePoint(id="a", de="Man spart Zeit.", after="Spart man Zeit.")


def test_the_sides_share_out_the_points_and_end_on_their_own_conclusion():
    argue = copy.deepcopy(prepared()["steps"][-1])
    ArgueStep.model_validate(argue)
    overlap = copy.deepcopy(argue)
    overlap["sides"][1]["points"] = ["c", "e", "f"]
    foreign = copy.deepcopy(argue)
    foreign["sides"][0]["conclusion"] = "d"
    same = copy.deepcopy(argue)
    same["sides"][1]["view"] = same["sides"][0]["view"]
    for broken in (overlap, foreign, same):
        with pytest.raises(ValidationError):
            ArgueStep.model_validate(broken)


def test_a_word_shows_its_plural_or_its_example():
    Word(de="bezahlen", pos="verb", en="to pay", drawing="coin_hand",
         example={"de": "Kann ich mit Karte bezahlen?", "en": "Can I pay by card?"})
    with pytest.raises(ValidationError, match="plural, not an example"):
        Word(de="Brot", article="das", pos="noun", en="bread",
             example={"de": "Ein Brot, bitte.", "en": "A loaf, please."})
    with pytest.raises(ValidationError):
        Word(de="Brot", article="das", pos="noun", en="bread", drawing="Brot!")


def test_a_picture_match_has_a_drawing_for_every_pair():
    match = {"kind": "match", "pictures": True, "pairs": [
        {"de": "der Kaffee", "en": "coffee", "drawing": "coffee"},
        {"de": "der Tee", "en": "tea", "drawing": "tea"},
        {"de": "das Wasser", "en": "water"}]}
    baecker = next(t for t in topics() if t.id == "baecker").model_dump(mode="json")
    baecker["steps"][5] = match
    with pytest.raises(ValidationError, match="picture match"):
        TopicContent.model_validate(baecker)
    match["pairs"][2]["drawing"] = "water"
    TopicContent.model_validate(baecker)


def test_the_format_is_read_back_from_the_steps():
    row = dict(id=PREPARED.id, level="B1", title_de=PREPARED.title_de,
               title_en=PREPARED.title_en, blurb_de=PREPARED.blurb_de,
               blurb_en=PREPARED.blurb_en, drawing=PREPARED.drawing,
               minutes=PREPARED.minutes, course=None, rev=1)
    pieces = [dict(id=f"x.{s.kind}.{n}", type=s.kind, v=1, rev=1, optional=False,
                   data=s.model_dump(mode="json", exclude={"kind"}))
              for n, s in enumerate(PREPARED.steps)]
    assert build(row, pieces).topic == PREPARED


# ---- Which app gets which ---------------------------------------------------------------

def test_the_trainings_alone_for_older_apps_every_format_with_v2(client, topics):
    with_prepared(topics)
    h = bearer()
    old = client.get("/v1/content/topics", headers=h)
    new = client.get("/v1/content/topics?v=2", headers=h)
    assert [t["id"] for t in old.json()["topics"]] == [
        t.id for t in topics.authored if t.format == "training" and t.level.value <= "A2"]
    assert {t["format"] for t in new.json()["topics"]} == {"training", "prepare"}
    assert new.json()["topics"][-1]["id"] == "probe_debate"
    assert new.json() == body_of(topics.authored, FORMATS_V2).model_dump(mode="json")
    assert old.headers["etag"] != new.headers["etag"]
    assert old.headers["etag"] == f'"{old.json()["version"]}"'
    assert new.headers["etag"] == f'"{new.json()["version"]}"'
    for path, r in (("/v1/content/topics", old), ("/v1/content/topics?v=2", new)):
        again = client.get(path, headers=h | {"If-None-Match": r.headers["etag"]})
        assert again.status_code == 304, path
    manifest = client.get("/v1/content/manifest", headers=h).json()["sets"]
    # (And the course's set, `topics.v3`: tests/test_course.py.)
    # (The course added topics.v3, and in its phase 4 the grammar cards.)
    assert manifest == {"topics": old.json()["version"], "topics.v2": new.json()["version"],
                        "topics.v3": manifest["topics.v3"], "grammar": manifest["grammar"]}


def test_the_old_list_route_holds_the_trainings(client, topics):
    with_prepared(topics)
    h = bearer()
    ids = [t["id"] for t in client.get("/v1/topics", headers=h).json()["topics"]]
    assert "probe_debate" not in ids
    assert ids == [t.id for t in topics.authored
                   if t.format == "training" and t.level.value <= "A2"]
    # The learner's own part covers every topic (a unit after A2 is the course's alone:
    # tests/test_course_after_a2.py).
    mine = client.get("/v1/me/topics", headers=h).json()["topics"]
    assert [t["id"] for t in mine] == [
        t.id for t in topics.authored if t.course is None or t.level.value <= "A2"]


def test_served_keeps_the_order_and_the_format_asked_for():
    every = [*topics(), PREPARED]
    assert [t.id for t in served(every, FORMATS_V1)] == [
        t.id for t in topics() if t.format == "training" and t.level.value <= "A2"]
    assert [t.id for t in served(every, FORMATS_V2)] == [
        t.id for t in every if t.course is None or t.level.value <= "A2"]


# ---- "Merken" for an expression ---------------------------------------------------------

def test_merken_keeps_an_expression_as_a_phrase_with_its_meaning(client, topics, memories):
    with_prepared(topics)
    h = bearer()
    r = client.post("/v1/topics/probe_debate/words", headers=h,
                    json={"lemma": "eine Entscheidung treffen"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "saved"
    ((_, _, word),) = memories.saved
    assert (word.lemma, word.pos, word.article, word.gloss) == (
        "eine Entscheidung treffen", "phrase", None, "to make a decision")
    again = client.post("/v1/topics/probe_debate/words", headers=h,
                        json={"lemma": "eine Entscheidung treffen"})
    assert again.json()["status"] == "already"
    mine = {t["id"]: t for t in client.get("/v1/me/topics", headers=h).json()["topics"]}
    assert mine["probe_debate"]["saved"] == ["eine Entscheidung treffen"]
    detail = client.get("/v1/topics/probe_debate", headers=h).json()
    assert detail["saved"] == ["eine Entscheidung treffen"]
    assert detail["format"] == "prepare"


def test_merken_refuses_what_isnt_the_topics(client, topics):
    with_prepared(topics)
    r = client.post("/v1/topics/probe_debate/words", headers=bearer(),
                    json={"lemma": "Brot"})
    assert r.status_code == 404
