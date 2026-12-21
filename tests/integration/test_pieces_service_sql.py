"""The backend's check against a real database (the local Supabase): what
the dashboard does to a piece, what the check then writes, and what is
served in between. These tests commit; each puts back what it changed."""

import asyncio
import json
from uuid import UUID

import pytest
from sqlalchemy import event

from app.content.topics import ContentCache
from app.pieces.catalog import catalog
from app.pieces.service import CHECKS, Ticker, check_round, checker_for
from app.pieces.store import SqlPieceStore
from app.topics.repository import SqlTopicRepository
from tests.conftest import bearer, make_token, settings
from tests.test_frozen_answers import FROZEN, ROUTES

NOBODY = UUID("00000000-0000-4000-8000-00000000ffff")
GAP = {"sentence": "Ich ___ aus Berlin.", "options": ["komme", "kommst", "kommt"],
       "en": "I come from Berlin."}
MINE = "test.service."  # ids of what these tests make
STAMP = f"{catalog().hash}.{CHECKS}.{catalog().lexicon_hash[:6]}"


@pytest.fixture
def store(local_sessions, raw_db):
    yield SqlPieceStore(local_sessions)
    raw_db.exec("delete from public.topic_pieces where piece_id like $1", MINE + "%")
    raw_db.exec("delete from public.pieces where id like $1", MINE + "%")


def round_(store):
    async def go():
        return await check_round(store, await checker_for(settings(), store))
    return asyncio.run(go())


def live(db, piece_id) -> bool:
    return db.val("select count(*) from public.pieces_live where id = $1", piece_id) == 1


def served(local_sessions) -> dict:
    """The set `topics.v3` as the backend builds it from the database now."""
    async def go():
        snapshot = await ContentCache().topics(SqlTopicRepository(local_sessions).content)
        return {t.id: t for t in snapshot.topics}
    return asyncio.run(go())


def test_the_first_round_checks_the_moved_content_again_and_all_of_it_stays_live(
        store, raw_db, local_sessions):
    round_(store)
    assert round_(store).any is False
    assert raw_db.val("select count(*) from public.pieces where checked_with = $1 and "
                      "owner = 'repo'", STAMP) == 281 + 252
    assert raw_db.val("select count(*) from public.pieces_live where owner = 'repo'") == 533
    assert raw_db.val("select count(*) from public.topics_live") == 28
    assert raw_db.val("select count(*) from public.grammar_cards_live") == 36
    assert raw_db.val("select count(*) from public.grammar_cards where checked_with = $1",
                      STAMP) == 36
    # (A piece no seed has written since the move.)
    report = json.loads(raw_db.val(
        "select check_report from public.pieces where id = 'hallo.match.1'"))
    assert report == {"ok": True, "errors": [], "warnings": [], "checked": True,
                      "by": "backend", "catalog": catalog().hash, "checks": CHECKS}
    rules = raw_db.rows("select distinct w ->> 'rule' as rule from public.topics t, "
                        "jsonb_array_elements(t.check_report -> 'warnings') w")
    assert {r["rule"] for r in rules} <= {"spelling"}
    assert len(served(local_sessions)) == 28


def test_a_piece_made_in_the_dashboard_from_draft_to_live(store, raw_db):
    piece = MINE + "gap"
    raw_db.exec("insert into public.pieces (id, type, data, level) values ($1, 'gap', "
                "$2::jsonb, 'A1')", piece, json.dumps(GAP | {"sentence": "Ich komme."}))
    # Saved with its mistake; the schema has nothing against it, the rules do.
    assert round_(store).pieces_refused == 1
    report = json.loads(raw_db.val("select check_report from public.pieces where id = $1",
                                   piece))
    assert [e["rule"] for e in report["errors"]] == ["one_gap"]
    said = raw_db.fails("update public.pieces set status = 'published' where id = $1", piece)
    assert "its last check found errors" in said and "exactly one gap" in said
    # Fixed, checked, published: live at once.
    raw_db.exec("update public.pieces set data = $2::jsonb where id = $1", piece,
                json.dumps(GAP))
    assert not live(raw_db, piece)
    assert round_(store).pieces == 1
    raw_db.exec("update public.pieces set status = 'published' where id = $1", piece)
    assert live(raw_db, piece)
    # Edited again: off the air until the next round.
    raw_db.exec("update public.pieces set data = data || '{\"en\": \"I am from Berlin.\"}' "
                "where id = $1", piece)
    assert not live(raw_db, piece)
    assert raw_db.val("select why from public.pieces_problems where id = $1", piece) == (
        "Waiting for its check (a minute or two).")
    round_(store)
    assert live(raw_db, piece)
    # Published straight away, before any check: live after the next round.
    raw_db.exec("insert into public.pieces (id, type, data, status) values ($1, 'gap', "
                "$2::jsonb, 'published')", piece + "2", json.dumps(GAP))
    assert not live(raw_db, piece + "2")
    round_(store)
    assert live(raw_db, piece + "2")


def test_a_topics_piece_edited_by_hand_takes_the_topic_off_until_checked(
        store, raw_db, local_sessions):
    round_(store)
    before = raw_db.row("select data, rev from public.pieces where id = 'hallo.gap.1'")
    try:
        raw_db.exec("update public.pieces set data = jsonb_set(data, '{en}', "
                    "'\"I am called Tom.\"') where id = 'hallo.gap.1'")
        assert "hallo" not in served(local_sessions)  # what the database says is live
        assert len(served(local_sessions)) == 27
        done = round_(store)
        assert (done.pieces, done.topics) == (1, 1)
        back = served(local_sessions)["hallo"]
        assert next(s for s in back.steps if s.kind == "gap").en == "I am called Tom."
        assert raw_db.val("select hand_edited from public.pieces where id = 'hallo.gap.1'")
        assert not raw_db.val("select hand_edited from public.topics where id = 'hallo'")
        # A hand edit that breaks what another piece points at: the pieces pass,
        # the composition doesn't, and the topic stays off with its reason.
        raw_db.exec("update public.pieces set data = jsonb_set(data, '{lines,0,de}', "
                    "'\"Guten Tag! Ich bin Lena.\"') where id = 'hallo.dialogue.1'")
        done = round_(store)
        assert done.topics_refused == 1
        assert "hallo" not in served(local_sessions)
        assert raw_db.val("select why from public.topics_problems where id = 'hallo'"
                          ).startswith("It has errors: A hear_pick names a line")
    finally:
        raw_db.exec("select set_config('app.pieces_seed', 'on', false)")
        raw_db.exec("update public.pieces p set hand_edited = false, data = o.content from "
                    "public.topic_steps_before_pieces o where p.id in ('hallo.gap.1', "
                    "'hallo.dialogue.1') and o.topic_id = 'hallo' and o.kind = p.type "
                    "and o.kind in ('gap', 'dialogue')")
        raw_db.exec("select set_config('app.pieces_seed', '', false)")
    assert raw_db.val("select data from public.pieces where id = 'hallo.gap.1'") == (
        before["data"])
    round_(store)
    assert len(served(local_sessions)) == 28


def test_one_instance_checks_at_a_time(store, local_sessions):
    other = SqlPieceStore(local_sessions)

    async def slow(db):
        await asyncio.sleep(0.4)
        return "checked"

    async def both():
        return await asyncio.gather(store.checking(slow), other.checking(slow))

    assert sorted(map(str, asyncio.run(both()))) == ["None", "checked"]
    # And free again afterwards.
    assert asyncio.run(store.checking(slow)) == "checked"


def test_the_ticker_forgets_the_kept_content_when_the_database_changed(store, raw_db):
    forgotten = []

    async def run(ticker):
        await ticker.tick()

    ticker = Ticker(store, lambda: checker_for(settings(), store), lambda: forgotten.append(1))
    asyncio.run(run(ticker))
    asyncio.run(run(ticker))
    assert forgotten == []
    raw_db.exec("insert into public.pieces (id, type, data) values ($1, 'gap', $2::jsonb)",
                MINE + "tick", json.dumps(GAP))
    asyncio.run(run(ticker))
    assert forgotten == [1]
    asyncio.run(run(ticker))
    assert forgotten == [1]


def test_a_learners_requests_only_read(sql_client, local_sessions, raw_db):
    """No check, no write, no setting: every statement a learner's request
    sends is a select, and no row of the content changes."""
    seen: list[str] = []
    engine = local_sessions.kw["bind"].sync_engine

    @event.listens_for(engine, "before_cursor_execute")
    def note(conn, cursor, statement, parameters, context, executemany):
        seen.append(" ".join(statement.split()).lower())

    stamp = raw_db.val("select public.pieces_stamp()")
    try:
        for name in ROUTES:
            headers = bearer(make_token(NOBODY))
            for extra in ({}, {"X-Pieces": "gap@1,words@1,dialogue@1"}):
                assert sql_client.get(ROUTES[name], headers=headers | extra).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert len(seen) > 50
    assert all(s.startswith("select") for s in seen), [s for s in seen
                                                       if not s.startswith("select")][:3]
    assert not any(word in s for s in seen for word in ("set_config", "advisory", "update ",
                                                         "insert ", "delete "))
    assert raw_db.val("select public.pieces_stamp()") == stamp


def test_the_frozen_bytes_after_the_backends_own_check(sql_client, store):
    round_(store)
    for name in ("content_topics", "content_topics_v2", "content_topics_v3", "me_topics",
                 "content_grammar", "content_manifest"):
        r = sql_client.get(ROUTES[name], headers=bearer(make_token(NOBODY)))
        assert r.content == (FROZEN / f"{name}.json").read_bytes(), name
