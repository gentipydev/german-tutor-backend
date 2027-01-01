"""GET /v1/me/topics: the learner's own part of every topic in one call
(their results, the words they kept, the English help), beside the content
the app keeps (GET /v1/content/topics)."""

from uuid import uuid4

from app.learners.schemas import CefrLevel, Learner
from app.topics.content import topics
from tests.conftest import bearer, make_token

# (A unit after A2 only for who has its course: tests/test_course_after_a2.py.)
IDS = [t.id for t in topics() if t.course is None or t.level.value <= "A2"]
# As an app from before the course counts (tests/test_course.py has a unit's
# whole count).
TOTAL = {t.id: t.classic_questions for t in topics()}


def learner(learners, level: str = "A2"):
    sub = uuid4()
    learners.rows[sub] = Learner(id=sub, display_name="Mia", level=CefrLevel(level))
    return sub, bearer(make_token(sub))


def test_every_topic_in_order_with_nothing_done_yet(client, learners):
    _, h = learner(learners)
    r = client.get("/v1/me/topics", headers=h)
    assert r.status_code == 200, r.text
    # (With the course: each topic's stations done, none yet.)
    assert r.json() == {"help": False, "topics": [
        {"id": t, "progress": None, "saved": [], "stations": {}} for t in IDS]}


def test_results_and_kept_words_are_the_ones_the_old_routes_show(client, learners):
    _, h = learner(learners, "A1")
    client.post("/v1/topics/arzt/progress", headers=h,
                json={"correct": 9, "total": TOTAL["arzt"]})
    client.post("/v1/topics/baecker/words", headers=h, json={"lemma": "Brezel"})
    client.post("/v1/topics/baecker/words", headers=h, json={"lemma": "bezahlen"})
    mine = client.get("/v1/me/topics", headers=h).json()
    assert mine["help"] is True  # A1
    by_id = {t["id"]: t for t in mine["topics"]}
    for topic in IDS:
        old = client.get(f"/v1/topics/{topic}", headers=h).json()
        assert by_id[topic]["progress"] == old["progress"]
        assert by_id[topic]["saved"] == old["saved"]
    assert by_id["arzt"]["progress"]["best_correct"] == 9
    assert by_id["baecker"]["saved"] == ["Brezel", "bezahlen"]  # in the topic's order


def test_it_answers_304_until_something_changes(client, learners):
    _, h = learner(learners)
    etag = client.get("/v1/me/topics", headers=h).headers["etag"]
    assert client.get("/v1/me/topics", headers=h | {"If-None-Match": etag}).status_code == 304
    client.post("/v1/topics/wochenende/progress", headers=h, json={"correct": 1, "total": 14})
    assert client.get("/v1/me/topics", headers=h | {"If-None-Match": etag}).status_code == 200


def test_it_needs_a_token(client):
    assert client.get("/v1/me/topics").status_code == 401
