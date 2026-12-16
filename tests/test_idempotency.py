"""Safe retries (app/core/idempotency.py): every write route takes an
`Idempotency-Key`; the same key gets the same answer and changes nothing,
another request under it is refused, and keys belong to one learner."""

from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.core import idempotency
from app.core.idempotency import Idem, fingerprint
from tests.conftest import bearer, make_token

KEY = "0f1e2d3c-4b5a-4968-8776-655443322110"


def keyed(h: dict, key: str = KEY) -> dict:
    return h | {"Idempotency-Key": key}


def test_a_repeated_patch_gets_the_same_answer_and_changes_nothing(client):
    h = bearer()
    body = {"preferences": {"speaking_pace": "slow"}}
    first = client.patch("/v1/me", headers=keyed(h), json=body)
    assert first.status_code == 200 and "idempotent-replayed" not in first.headers
    # Meanwhile another change, without a key.
    client.patch("/v1/me", headers=h, json={"preferences": {"speaking_pace": "natural"}})
    again = client.patch("/v1/me", headers=keyed(h), json=body)
    assert again.status_code == 200
    assert again.headers["idempotent-replayed"] == "true"
    assert again.json() == first.json()  # the same answer
    # ... and the replay wrote nothing: the newer change stays.
    assert client.get("/v1/me", headers=h).json()["preferences"]["speaking_pace"] == "natural"


def test_a_repeated_finish_counts_once(client):
    h = bearer()
    body = {"correct": 10, "total": 14}
    first = client.post("/v1/topics/baecker/progress", headers=keyed(h), json=body)
    for _ in range(3):
        again = client.post("/v1/topics/baecker/progress", headers=keyed(h), json=body)
        assert again.json() == first.json()
        assert again.headers["idempotent-replayed"] == "true"
    progress = client.get("/v1/topics/baecker", headers=h).json()["progress"]
    assert progress["times_done"] == 1
    # A new key is a new training.
    client.post("/v1/topics/baecker/progress", headers=keyed(h, KEY + "-2"), json=body)
    assert client.get("/v1/topics/baecker", headers=h).json()["progress"]["times_done"] == 2


def test_a_repeated_merken_gets_its_first_answer(client, memories):
    h = bearer()
    first = client.post("/v1/topics/baecker/words", headers=keyed(h), json={"lemma": "Brot"})
    assert first.json()["status"] == "saved"
    again = client.post("/v1/topics/baecker/words", headers=keyed(h), json={"lemma": "Brot"})
    assert again.json() == first.json()  # "saved", not "already": the same answer
    assert len(memories.saved) == 1
    # Without a key, a second "Merken" is told it's kept already, as before.
    assert client.post("/v1/topics/baecker/words", headers=h,
                       json={"lemma": "Brot"}).json()["status"] == "already"


@pytest.mark.parametrize("second", [
    ("PATCH", "/v1/me", {"preferences": {"speaking_pace": "natural"}}),
    ("POST", "/v1/topics/arzt/progress", {"correct": 10, "total": 14}),
    ("POST", "/v1/topics/baecker/progress", {"correct": 11, "total": 14}),
])
def test_the_same_key_for_another_request_is_refused(client, second):
    h = bearer()
    client.post("/v1/topics/baecker/progress", headers=keyed(h),
                json={"correct": 10, "total": 14})
    method, path, body = second
    r = client.request(method, path, headers=keyed(h), json=body)
    assert r.status_code == 422
    assert "Idempotency-Key" in r.json()["detail"]


def test_another_learners_key_is_theirs_alone(client, learners):
    mia, ben = uuid4(), uuid4()
    body = {"correct": 10, "total": 14}
    a = client.post("/v1/topics/baecker/progress", headers=keyed(bearer(make_token(mia))),
                    json=body)
    b = client.post("/v1/topics/baecker/progress", headers=keyed(bearer(make_token(ben))),
                    json=body)
    assert a.status_code == b.status_code == 200
    assert "idempotent-replayed" not in b.headers  # Ben's own write, not Mia's answer
    for who in (mia, ben):
        progress = client.get("/v1/topics/baecker", headers=bearer(make_token(who))).json()
        assert progress["progress"]["times_done"] == 1


@pytest.mark.parametrize("bad", ["short", "a b c d e f g h", "x" * 129, "dollar$sign-1234"])
def test_a_key_must_look_like_one(client, bad):
    r = client.patch("/v1/me", headers=keyed(bearer(), bad), json={"display_name": "Mia"})
    assert r.status_code == 422


def test_a_refused_write_leaves_the_key_free(client):
    h = bearer()
    bad = client.post("/v1/topics/baecker/progress", headers=keyed(h),
                      json={"correct": 10, "total": 13})  # the wrong total
    assert bad.status_code == 422
    good = client.post("/v1/topics/baecker/progress", headers=keyed(h),
                       json={"correct": 10, "total": 14})
    assert good.status_code == 200 and "idempotent-replayed" not in good.headers


def test_without_a_key_nothing_changes(client):
    h = bearer()
    for _ in range(2):
        client.post("/v1/topics/baecker/progress", headers=h, json={"correct": 10, "total": 14})
    assert client.get("/v1/topics/baecker", headers=h).json()["progress"]["times_done"] == 2


def test_the_fingerprint_is_the_request():
    a = fingerprint("POST", "/v1/topics/baecker/progress", {"correct": 1, "total": 14})
    assert a == fingerprint("POST", "/v1/topics/baecker/progress", {"total": 14, "correct": 1})
    assert a != fingerprint("POST", "/v1/topics/arzt/progress", {"correct": 1, "total": 14})
    assert a != fingerprint("PATCH", "/v1/topics/baecker/progress", {"correct": 1, "total": 14})
    assert len(a) == 64


# ---- The SQL, compiled without a database ------------------------------------------

def sql(statement) -> str:
    return str(statement.compile(dialect=postgresql.dialect()))


def test_every_statement_names_the_learner():
    idem = Idem(uuid4(), KEY, "0" * 64)
    from datetime import UTC, datetime
    for statement in (idempotency.claim_statement(idem), idempotency.stored_statement(idem),
                      idempotency.remember_statement(idem, {}),
                      idempotency.forget_old_statement(idem.learner_id, datetime.now(UTC))):
        text = sql(statement)
        assert "learner_id" in text
        if not text.startswith("INSERT"):
            where = text.split("WHERE ", 1)[1]
            assert "idempotency_keys.learner_id = %(learner_id_1)s::UUID" in where, text


def test_the_claim_never_overwrites():
    text = sql(idempotency.claim_statement(Idem(uuid4(), KEY, "0" * 64)))
    assert text.startswith("INSERT INTO idempotency_keys")
    assert "ON CONFLICT (learner_id, key) DO NOTHING" in text
    assert text.endswith("RETURNING idempotency_keys.key")
