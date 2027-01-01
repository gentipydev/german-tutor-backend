"""The topic routes against the in-memory repository: the topics and their
steps, a finished training's score, "Merken", and that a learner only ever
sees and changes their own results and words."""

from uuid import UUID, uuid4

import pytest

from app.learners.schemas import CefrLevel, Learner
from app.topics.content import topics
from tests.conftest import bearer, make_token

# What every app gets (a unit after A2 only who has its course:
# tests/test_course_after_a2.py).
IDS = [t.id for t in topics() if t.course is None or t.level.value <= "A2"]
# What the old list route holds: the trainings (A0–A2), in order.
TRAININGS = [t.id for t in topics() if t.format == "training" and t.level.value <= "A2"]
# What a go scores in an app from before the course (the classic step kinds),
# as these tests send it; a unit's whole count, with its listening exercises,
# is tests/test_course.py's.
TOTAL = {t.id: t.classic_questions for t in topics()}


def learner(learners, level: str = "A2") -> tuple[UUID, dict[str, str]]:
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, display_name="Mia", level=CefrLevel(level))
    return sub, bearer(make_token(sub))


def finish(client, h, topic: str = "baecker", correct: int = 10, total: int | None = None):
    total = TOTAL.get(topic, 14) if total is None else total
    return client.post(f"/v1/topics/{topic}/progress", headers=h,
                       json={"correct": correct, "total": total})


# ---- The list ---------------------------------------------------------------------------

def test_the_trainings_in_order(client, learners):
    _, h = learner(learners)
    r = client.get("/v1/topics", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [t["id"] for t in body["topics"]] == TRAININGS
    first = body["topics"][0]
    assert first["title_de"] == "Hallo!" and first["drawing"] == "hallo"
    assert first["level"] == "A0" and first["minutes"] == 2
    assert first["step_count"] == 5 and first["questions"] == TOTAL["hallo"]
    baecker = next(t for t in body["topics"] if t["id"] == "baecker")
    assert (baecker["drawing"], baecker["level"], baecker["step_count"],
            baecker["questions"]) == ("bakery", "A1", 9, 14)
    assert all(t["progress"] is None for t in body["topics"])
    # The list carries no steps: they come with one topic.
    assert "steps" not in first


@pytest.mark.parametrize(("level", "help_"), [("A0", True), ("A1", True), ("A2", False),
                                             ("B1", False), ("C2", False)])
def test_help_is_on_for_a0_and_a1_only(client, learners, level, help_):
    _, h = learner(learners, level)
    assert client.get("/v1/topics", headers=h).json()["help"] is help_
    assert client.get("/v1/topics/arzt", headers=h).json()["help"] is help_


def test_the_list_shows_each_learners_own_results(client, learners):
    _, mia = learner(learners)
    _, leo = learner(learners)
    assert finish(client, mia, "arzt", 12).status_code == 200
    assert finish(client, leo, "bahnhof", 7).status_code == 200

    def results(h):
        return {t["id"]: t["progress"] for t in client.get("/v1/topics", headers=h)
                .json()["topics"]}

    mine, theirs = results(mia), results(leo)
    assert mine["arzt"]["best_correct"] == 12 and mine["bahnhof"] is None
    assert theirs["bahnhof"]["best_correct"] == 7 and theirs["arzt"] is None
    assert mine["baecker"] is None and theirs["baecker"] is None


# ---- One topic ----------------------------------------------------------------------------

def test_a_topic_has_its_steps_in_order(client, learners):
    _, h = learner(learners)
    r = client.get("/v1/topics/baecker", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    kinds = [s["kind"] for s in body["steps"]]
    assert kinds[:2] == ["words", "dialogue"]
    assert set(kinds[2:]) == {"gap", "article", "build", "match"}
    assert body["step_count"] == len(body["steps"]) == 9
    assert body["questions"] == 14 and body["saved"] == [] and body["progress"] is None
    words = body["steps"][0]["words"]
    assert {k: words[2][k] for k in ("de", "article", "pos", "plural", "en")} == {
        "de": "Brezel", "article": "die", "pos": "noun", "plural": "Brezeln",
        "en": "pretzel"}
    # A verb has neither article nor plural: both null.
    assert {k: words[6][k] for k in ("de", "article", "pos", "plural", "en")} == {
        "de": "bezahlen", "article": None, "pos": "verb", "plural": None, "en": "to pay"}
    dialogue = body["steps"][1]
    assert dialogue["partner"] == {"de": "Verkäuferin", "en": "Shop assistant"}
    assert sum(1 for line in dialogue["lines"] if line["choices"]) == 4


def test_every_kind_comes_as_the_app_reads_it(client, learners):
    _, h = learner(learners)
    steps = client.get("/v1/topics/bahnhof", headers=h).json()["steps"]
    by_kind: dict = {}
    for s in steps:
        by_kind.setdefault(s["kind"], s)  # the first of each kind
    assert {k: by_kind["gap"][k] for k in ("kind", "sentence", "options", "en")} == {
        "kind": "gap", "sentence": "Der Zug fährt ___ Gleis 7.",
        "options": ["von", "nach", "mit"], "en": "The train leaves from platform 7."}
    assert by_kind["article"] == {"kind": "article", "noun": "Fahrkarte",
                                  "article": "die", "en": "the ticket"}
    assert by_kind["build"]["tiles"] == ["Wann", "fährt", "der"]
    assert {k: by_kind["match"]["pairs"][0][k] for k in ("de", "en")} == {
        "de": "der Zug", "en": "train"}


@pytest.mark.parametrize("topic", ["kochen", "BAECKER", "b", "x" * 60, "baecker;drop"])
def test_an_unknown_topic_is_404(client, learners, topic):
    _, h = learner(learners)
    assert client.get(f"/v1/topics/{topic}", headers=h).status_code == 404
    assert finish(client, h, topic).status_code == 404
    r = client.post(f"/v1/topics/{topic}/words", headers=h, json={"lemma": "Brot"})
    assert r.status_code == 404


@pytest.mark.parametrize(("method", "path"), [
    ("get", "/v1/topics"), ("get", "/v1/topics/baecker"),
    ("post", "/v1/topics/baecker/progress"), ("post", "/v1/topics/baecker/words")])
def test_no_token_is_401(client, method, path):
    body = {"correct": 1, "total": 14} if path.endswith("progress") else {"lemma": "Brot"}
    r = client.get(path) if method == "get" else client.post(path, json=body)
    assert r.status_code == 401


# ---- Progress ----------------------------------------------------------------------------

def test_the_first_finish_is_the_best_and_the_last(client, learners):
    _, h = learner(learners)
    r = finish(client, h, "baecker", 11)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["first"] is True and body["improved"] is False
    p = body["progress"]
    assert (p["best_correct"], p["best_total"], p["last_correct"], p["last_total"],
            p["times_done"]) == (11, 14, 11, 14, 1)
    assert p["first_done_at"] == p["last_done_at"]
    detail = client.get("/v1/topics/baecker", headers=h).json()
    assert detail["progress"] == p


def test_a_better_score_becomes_the_best_a_worse_one_only_the_last(client, learners):
    _, h = learner(learners)
    finish(client, h, "wochenende", 9)
    up = finish(client, h, "wochenende", 13).json()
    assert up["improved"] is True and up["first"] is False
    assert (up["progress"]["best_correct"], up["progress"]["times_done"]) == (13, 2)
    down = finish(client, h, "wochenende", 6).json()
    assert down["improved"] is False
    p = down["progress"]
    assert (p["best_correct"], p["last_correct"], p["times_done"]) == (13, 6, 3)
    same = finish(client, h, "wochenende", 13).json()
    assert same["improved"] is False and same["progress"]["times_done"] == 4


# (The course: a unit's total may be anything from its classic count, 15, to
# its whole count, 18; outside that it is refused as before.)
@pytest.mark.parametrize(("correct", "total"), [(16, 15), (5, 14), (5, 19), (-1, 15),
                                                (0, 0)])
def test_a_score_that_cant_be_is_422(client, learners, topics, correct, total):
    sub, h = learner(learners)
    assert finish(client, h, "arzt", correct, total).status_code == 422
    assert topics.progress == {}


@pytest.mark.parametrize("body", [{}, {"correct": 3}, {"correct": 3, "total": 14, "x": 1},
                                  {"correct": "drei", "total": 14}])
def test_a_malformed_score_is_422(client, learners, body):
    _, h = learner(learners)
    r = client.post("/v1/topics/arzt/progress", headers=h, json=body)
    assert r.status_code == 422


def test_zero_right_is_a_result_too(client, learners):
    _, h = learner(learners)
    body = finish(client, h, "bahnhof", 0).json()
    assert body["progress"]["best_correct"] == 0 and body["first"] is True


def test_finishing_never_touches_another_learners_results(client, learners, topics):
    mia_id, mia = learner(learners)
    leo_id, leo = learner(learners)
    finish(client, mia, "baecker", 14)
    finish(client, leo, "baecker", 3)
    finish(client, leo, "baecker", 4)
    assert topics.progress[(mia_id, "baecker")].best_correct == 14
    assert topics.progress[(mia_id, "baecker")].times_done == 1
    assert topics.progress[(leo_id, "baecker")].best_correct == 4
    assert client.get("/v1/topics/baecker", headers=mia).json()["progress"][
        "last_correct"] == 14


# ---- Merken -------------------------------------------------------------------------------

def test_merken_keeps_the_word_as_the_tutor_does(client, learners, memories):
    sub, h = learner(learners)
    r = client.post("/v1/topics/baecker/words", headers=h, json={"lemma": "Brezel"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "saved" and r.json()["saved_at"]
    ((who, session, word),) = memories.saved
    assert who == sub and session is None
    assert (word.lemma, word.pos, word.article, word.gloss, word.source) == (
        "Brezel", "noun", "die", "pretzel", "saved")
    assert client.get("/v1/topics/baecker", headers=h).json()["saved"] == ["Brezel"]


def test_merken_twice_says_already(client, learners, memories):
    _, h = learner(learners)
    first = client.post("/v1/topics/arzt/words", headers=h, json={"lemma": "wehtun"}).json()
    again = client.post("/v1/topics/arzt/words", headers=h, json={"lemma": "wehtun"}).json()
    assert first["status"] == "saved" and again["status"] == "already"
    assert again["saved_at"] == first["saved_at"]
    assert len(memories.saved) == 1


def test_a_phrase_and_a_verb_keep_no_article(client, learners, memories):
    _, h = learner(learners)
    client.post("/v1/topics/bahnhof/words", headers=h, json={"lemma": "hin und zurück"})
    client.post("/v1/topics/bahnhof/words", headers=h, json={"lemma": "umsteigen"})
    kept = {w.lemma: (w.pos, w.article) for _, _, w in memories.saved}
    assert kept == {"hin und zurück": ("phrase", None), "umsteigen": ("verb", None)}


@pytest.mark.parametrize("lemma", ["Fahrrad", "brezel", "die Brezel", "Bahnhof", " Brezel"])
def test_only_the_topics_own_words_can_be_kept(client, learners, memories, lemma):
    _, h = learner(learners)
    r = client.post("/v1/topics/baecker/words", headers=h, json={"lemma": lemma})
    assert r.status_code == 404
    assert memories.saved == []


def test_a_word_kept_by_the_tutor_shows_as_kept(client, learners, memories):
    """Kept in a conversation ("merk dir Fahrkarte"): the topic knows it."""
    import asyncio

    from app.brain.repository import NewWord

    sub, h = learner(learners)
    asyncio.run(memories.save_word(sub, uuid4(), NewWord("Fahrkarte", "noun", "die")))
    assert client.get("/v1/topics/bahnhof", headers=h).json()["saved"] == ["Fahrkarte"]


def test_kept_words_are_each_learners_own(client, learners):
    _, mia = learner(learners)
    _, leo = learner(learners)
    client.post("/v1/topics/wochenende/words", headers=mia, json={"lemma": "Kino"})
    assert client.get("/v1/topics/wochenende", headers=mia).json()["saved"] == ["Kino"]
    assert client.get("/v1/topics/wochenende", headers=leo).json()["saved"] == []
    r = client.post("/v1/topics/wochenende/words", headers=leo, json={"lemma": "Kino"})
    assert r.json()["status"] == "saved"  # theirs, not Mia's


def test_saved_follows_the_topics_word_order(client, learners):
    _, h = learner(learners)
    for lemma in ["Zeit haben", "Fahrrad", "Wochenende"]:
        client.post("/v1/topics/wochenende/words", headers=h, json={"lemma": lemma})
    assert client.get("/v1/topics/wochenende", headers=h).json()["saved"] == [
        "Wochenende", "Fahrrad", "Zeit haben"]


# ---- Failures ------------------------------------------------------------------------------

def test_a_database_failure_is_503(client, learners, topics):
    from sqlalchemy.exc import OperationalError

    _, h = learner(learners)
    topics.fail = OperationalError("select", {}, Exception("down"))
    assert client.get("/v1/topics", headers=h).status_code == 503


def test_no_test_can_reach_the_hosted_database():
    from app.topics.repository import SqlTopicRepository

    with pytest.raises(AssertionError, match="SqlTopicRepository"):
        SqlTopicRepository(None)  # type: ignore[arg-type]


def test_the_content_the_routes_serve_is_content_json(client):
    every = client.get("/v1/content/topics?v=2", headers=bearer()).json()["topics"]
    assert [t["id"] for t in every] == IDS
