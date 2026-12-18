"""The proof of the move: the backend, reading the pieces in a real
database (the local Supabase, moved by the four migrations), answers an app
that sends no `X-Pieces` with exactly the bytes main 852de83 answered with
from `topic_steps` (tests/snapshots/frozen_2026_12_18/)."""

from uuid import UUID

import pytest

from tests.conftest import bearer, make_token
from tests.test_frozen_answers import FROZEN, ROUTES
from tests.test_pieces_serving import ALL, frozen, stripped

# A learner with no results (the local database may hold test learners).
NOBODY = UUID("00000000-0000-4000-8000-00000000ffff")


@pytest.mark.parametrize("name", [n for n in ROUTES if n != "content_grammar"])
def test_the_database_serves_the_frozen_bytes(sql_client, name):
    r = sql_client.get(ROUTES[name], headers=bearer(make_token(NOBODY)))
    assert r.status_code == 200, r.text
    assert r.content == (FROZEN / f"{name}.json").read_bytes(), ROUTES[name]


def test_the_database_gives_each_step_its_piece_and_each_topic_its_rev(sql_client, db):
    r = sql_client.get("/v1/content/topics?v=3",
                       headers=bearer(make_token(NOBODY)) | {"X-Pieces": ALL})
    body = r.json()
    assert stripped(body) == frozen("content_topics_v3")["topics"]
    rows = {(r["topic_id"], r["position"]): r for r in db.rows(
        "select c.topic_id, c.position, p.id, p.type, p.v, p.rev from public.topic_pieces c "
        "join public.pieces p on p.id = c.piece_id")}
    revs = dict(db.rows("select id, rev from public.topics") and [
        (t["id"], t["rev"]) for t in db.rows("select id, rev from public.topics")])
    served = 0
    for topic in body["topics"]:
        assert topic["rev"] == revs[topic["id"]]
        for position, step in enumerate(topic["steps"]):
            row = rows[topic["id"], position]
            assert (step["id"], step["type"], step["v"], step["rev"]) == (
                row["id"], row["type"], row["v"], row["rev"])
            served += 1
    assert served == 281
