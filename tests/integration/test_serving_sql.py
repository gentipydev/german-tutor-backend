"""The proof of the move: the backend, reading the pieces in a real
database (the local Supabase, moved by the four migrations), answers an app
that sends no `X-Pieces` with exactly the bytes main 852de83 answered with
from `topic_steps`, and for the grammar cards from its own code
(tests/snapshots/frozen_2026_12_18/)."""

from uuid import UUID

import pytest

from tests.conftest import bearer, make_token
from tests.test_frozen_answers import FROZEN, ROUTES
from tests.test_pieces_serving import ALL, frozen, stripped

# A learner with no results (the local database may hold test learners).
NOBODY = UUID("00000000-0000-4000-8000-00000000ffff")


@pytest.mark.parametrize("name", list(ROUTES))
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
    assert served == 561


def test_the_database_gives_each_card_its_rev_and_each_of_its_pieces(sql_client, db):
    plain = frozen("content_grammar")["cards"]
    r = sql_client.get("/v1/content/grammar",
                       headers=bearer(make_token(NOBODY)) | {"X-Pieces": ALL})
    body = r.json()
    assert r.headers["etag"] == f'"{body["version"]}"' and "X-Pieces" in r.headers["vary"]
    rows = {(r["pattern_key"], r["position"]): r for r in db.rows(
        "select g.pattern_key, g.position, g.role, p.id, p.type, p.rev "
        "from public.grammar_card_pieces g join public.pieces p on p.id = g.piece_id")}
    served = 0
    for before, card in zip(plain, body["cards"], strict=True):
        assert card["rev"] == db.val(
            "select rev from public.grammar_cards where pattern_key = $1", card["key"])
        assert rows[card["key"], 0]["role"] == "scene"  # which this set doesn't show
        position = 1
        for role, items in (("example", card["examples"]), ("exercise", card["exercises"])):
            for item in items:
                row = rows[card["key"], position]
                assert (item["id"], item["type"], item["v"], item["rev"], role) == (
                    row["id"], row["type"], 1, row["rev"], row["role"])
                position += 1
                served += 1
        # Without what X-Pieces adds, it is the card as before.
        extra = {"id", "type", "v", "rev"}
        assert {k: v for k, v in card.items() if k not in ("rev", "examples", "exercises")
                } == {k: v for k, v in before.items() if k not in ("examples", "exercises")}
        assert [{k: v for k, v in e.items() if k not in extra}
                for e in card["examples"]] == before["examples"]
        assert [{k: v for k, v in e.items() if k not in extra}
                for e in card["exercises"]] == before["exercises"]
    assert served == 84 + 168
    # An app that can't draw a card's example gets no card; one that can't draw
    # a build gets the cards without builds.
    none = sql_client.get("/v1/content/grammar", headers=bearer(make_token(NOBODY)) | {
        "X-Pieces": ALL.replace("grammar.example@1,", "")}).json()
    assert none["cards"] == []
    fewer = sql_client.get("/v1/content/grammar", headers=bearer(make_token(NOBODY)) | {
        "X-Pieces": ALL.replace("build@1,", "")}).json()
    with_build = {c["key"] for c in plain if any(e["kind"] == "build" for e in c["exercises"])}
    assert {c["key"] for c in fewer["cards"]} == {c["key"] for c in plain} - with_build


def test_naming_an_exercises_rule_changes_nothing_that_is_served(db):
    """The unit exercises name their rule since 2026-12-21. That is no change
    of a piece or its topic (no new `rev`, nothing off the air), so no phone
    fetches anything again."""
    def state() -> list[dict]:
        return db.rows(
            "select p.id, p.rev, p.checksum, t.id as topic, t.rev as topic_rev, "
            "t.checksum as topic_checksum from public.pieces_live p "
            "join public.topic_pieces c on c.piece_id = p.id "
            "join public.topics_live t on t.id = c.topic_id "
            "where p.type in ('gap', 'build', 'article') and p.level in ('A0', 'A1', 'A2') "
            "order by p.id")

    named = state()
    assert len(named) == 120
    ids = [r["id"] for r in named]
    assert db.val("select count(*) from public.pieces where id = any($1) "
                  "and pattern_key is not null", ids) == 116
    db.as_seed()
    db.exec("update public.pieces set pattern_key = null, tags = '{}' where id = any($1)", ids)
    assert state() == named  # without it, as with it


def test_the_path_names_each_unit_exercises_rule_from_the_database(sql_client):
    from app.pieces.content import repo_topics

    body = sql_client.get("/v1/content/path", headers=bearer(make_token(NOBODY)) | {
        "X-Pieces": f"{ALL},grammar_path@1"}).json()
    assert body["exercises"] == {
        p.id: p.pattern_key for t in repo_topics() if t.fields["level"] <= "A2"
        for p in t.pieces if p.pattern_key is not None and p.type != "grammar"}
