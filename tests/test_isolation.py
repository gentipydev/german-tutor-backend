"""One learner never reads or writes another's data, on the routes the data
job added or changed: the start-up call, the learner's topics, conditional
GETs, keyed writes and the latest-edit rule."""

from uuid import uuid4

from tests.conftest import bearer, make_token


def two(client):
    mia, ben = uuid4(), uuid4()
    return (mia, bearer(make_token(mia))), (ben, bearer(make_token(ben, email="ben@example.com",
                                                                   user_metadata={"full_name": "Ben"})))


def test_the_start_up_call_is_each_ones_own(client):
    (mia, hm), (ben, hb) = two(client)
    client.patch("/v1/me", headers=hm, json={"level": "B1", "preferences": {"tutor": "emma"}})
    m = client.get("/v1/bootstrap", headers=hm).json()
    b = client.get("/v1/bootstrap", headers=hb).json()
    assert m["me"]["id"] == str(mia) and b["me"]["id"] == str(ben)
    assert b["me"]["level"] == "A1" and b["tutor"] is None
    assert b["me"]["display_name"] == "Ben" and b["me"]["email"] == "ben@example.com"


def test_topic_results_and_kept_words_are_each_ones_own(client):
    (_, hm), (_, hb) = two(client)
    client.post("/v1/topics/baecker/progress", headers=hm, json={"correct": 12, "total": 14})
    client.post("/v1/topics/baecker/words", headers=hm, json={"lemma": "Brot"})
    ben = client.get("/v1/me/topics", headers=hb).json()
    assert all(t["progress"] is None and t["saved"] == [] for t in ben["topics"])
    mia = {t["id"]: t for t in client.get("/v1/me/topics", headers=hm).json()["topics"]}
    assert mia["baecker"]["saved"] == ["Brot"]


def test_an_etag_never_shows_another_learners_data(client):
    (_, hm), (_, hb) = two(client)
    etag = client.get("/v1/me", headers=hm).headers["etag"]
    r = client.get("/v1/me", headers=hb | {"If-None-Match": etag})
    assert r.status_code == 200 and r.json()["display_name"] == "Ben"


def test_a_key_replays_only_to_its_learner(client):
    (_, hm), (_, hb) = two(client)
    key = {"Idempotency-Key": "shared-key-0001"}
    client.patch("/v1/me", headers=hm | key, json={"display_name": "Mimi"})
    r = client.patch("/v1/me", headers=hb | key, json={"display_name": "Benny"})
    assert r.status_code == 200 and "idempotent-replayed" not in r.headers
    assert r.json()["display_name"] == "Benny"
    assert client.get("/v1/me", headers=hm).json()["display_name"] == "Mimi"


def test_one_learners_edit_times_never_hold_back_anothers(client):
    (_, hm), (_, hb) = two(client)
    client.patch("/v1/me", headers=hm | {"Edited-At": "2026-12-16T12:00:00+00:00"},
                 json={"level": "C1"})
    r = client.patch("/v1/me", headers=hb | {"Edited-At": "2026-12-16T11:00:00+00:00"},
                     json={"level": "A2"})
    assert r.json()["level"] == "A2"


def test_nothing_a_test_builds_can_reach_the_hosted_services():
    """The settings a test gets by mistake (a server it starts, a repository
    built without a double) point nowhere, though the developer's `.env` holds
    the hosted database."""
    from app.core.config import Settings, get_settings

    for found in (get_settings(), Settings()):
        assert "127.0.0.1:1/" in found.database_url.get_secret_value()
        assert found.openai_api_key.get_secret_value() == "sk-test"
        assert found.live_endpoint.startswith("ws://127.0.0.1:1/")
