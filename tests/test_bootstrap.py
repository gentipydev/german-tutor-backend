"""GET /v1/bootstrap: the app's first screens in one round trip: the learner
(created on first sign-in), who teaches them, and the content versions."""

from uuid import uuid4

from app.content.topics import FORMATS_V2, served, served_course, version_of
from app.topics.content import topics
from tests.conftest import bearer, make_token


def test_one_call_has_the_profile_the_tutor_and_the_content_versions(client, learners):
    sub = uuid4()
    h = bearer(make_token(sub))
    r = client.get("/v1/bootstrap", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["me"] == client.get("/v1/me", headers=h).json()
    assert body["me"]["id"] == str(sub) and sub in learners.rows  # created
    assert body["tutor"] is None  # not chosen yet: Nico
    # (With the course: its set, and its two switches at their defaults.)
    # (The grammar cards joined the sets with the course's phase 4.)
    from app.grammar.cards import grammar
    assert body["content"] == {"topics": version_of(served(topics())),
                               "topics.v2": version_of(served(topics(), FORMATS_V2)),
                               "topics.v3": version_of(served_course(topics())),
                               "grammar": grammar().version}
    assert body["course"] == {"levels": ["A0", "A1", "A2"],
                              "limit_levels": ["A0", "A1", "A2", "B1", "B2", "C1", "C2"]}
    # (The server's clock comes in the `Date` header, which uvicorn adds in
    # front of the app; the test client has none.)


def test_the_chosen_tutor_comes_with_it(client):
    h = bearer()
    client.patch("/v1/me", headers=h, json={"preferences": {"tutor": "emma"}})
    body = client.get("/v1/bootstrap", headers=h).json()
    assert body["tutor"] == "emma"
    assert body["me"]["preferences"]["tutor"] == "emma"


def test_unchanged_it_answers_304(client):
    h = bearer()
    etag = client.get("/v1/bootstrap", headers=h).headers["etag"]
    assert client.get("/v1/bootstrap", headers=h | {"If-None-Match": etag}).status_code == 304
    client.patch("/v1/me", headers=h, json={"level": "B1"})
    r = client.get("/v1/bootstrap", headers=h | {"If-None-Match": etag})
    assert r.status_code == 200 and r.json()["me"]["level"] == "B1"


def test_it_needs_a_token(client):
    assert client.get("/v1/bootstrap").status_code == 401
