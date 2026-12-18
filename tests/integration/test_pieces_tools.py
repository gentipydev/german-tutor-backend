"""scripts/pieces.py's commands against a real database (the local
Supabase). These tests commit; each puts back what it changed."""

import asyncio
import json
import shutil
from pathlib import Path

import pytest

from app.pieces import snapshot, tools
from app.pieces.catalog import catalog
from app.pieces.content import ROOT
from app.pieces.service import checker_for
from app.pieces.store import SqlPieceStore
from tests.conftest import settings
from tests.test_pieces_tools import SAMPLE, edit, piece

BATCH = "test-sample"


@pytest.fixture
def store(local_sessions, raw_db):
    store = SqlPieceStore(local_sessions)
    asyncio.run(tools.check(store, asyncio.run(checker_for(settings(), store))))
    yield store
    raw_db.exec("delete from public.pieces where batch = $1 or id like 'test.tools.%'", BATCH)


def run(coroutine):
    return asyncio.run(coroutine)


def checker(store):
    return run(checker_for(settings(), store))


def test_the_export_of_the_database_is_the_repos_snapshot(store, tmp_path):
    said = run(tools.export(store, tmp_path))
    assert "wrote 28 topics, 26 grammar cards and 437 pieces" in said[0]
    for folder in ("topics", "grammar", "pieces"):
        mine = sorted(p.name for p in (tmp_path / folder).iterdir())
        assert mine == sorted(p.name for p in (tools.SNAPSHOT / folder).iterdir())
        for name in mine:
            assert (tmp_path / folder / name).read_bytes() == (
                tools.SNAPSHOT / folder / name).read_bytes(), name


def test_a_seed_runs_as_written_and_leaves_a_hand_edited_row(store, raw_db, tmp_path):
    """content/ changes in three places; one of the rows was edited in the
    dashboard meanwhile. The migration the seed writes changes the two
    others, live at once, and warns about the third."""
    content = tmp_path / "content"
    shutil.copytree(ROOT, content)

    def change(t):
        piece(t, "hallo.gap.1")["data"]["en"] = "The seed's version."
        piece(t, "hallo.article.1")["data"]["en"] = "a name"
        t["title_en"] = "Hello there!"
        t["pieces"].append({"id": "test.tools.gap", "type": "gap", "v": 1, "data": {
            "sentence": "Ich ___ Lena.", "options": ["heiße", "heißt", "heißen"]}})

    edit(content, "hallo", change)
    code, said = tools.seed_migration(checker(store), "test_seed", content=content,
                                      snapshot_root=content / "snapshot", migrations=tmp_path,
                                      stamp="20270101000000")
    assert code == 0, said
    sql = (tmp_path / "20270101000000_content_test_seed.sql").read_text(encoding="utf-8")
    warnings: list[str] = []
    raw_db.conn.add_log_listener(lambda conn, message: warnings.append(message.message))
    before = raw_db.row("select rev from public.topics where id = 'hallo'")
    raw_db.exec("begin")
    try:
        # Meanwhile, in the dashboard:
        raw_db.exec("update public.pieces set data = jsonb_set(data, '{en}', "
                    "'\"The hand''s version.\"') where id = 'hallo.gap.1'")
        raw_db.exec(sql)
        rows = {r["id"]: r for r in raw_db.rows(
            "select id, data, hand_edited, checked_checksum = checksum as checked, status, "
            "owner, level::text as level from public.pieces where id in ('hallo.gap.1', "
            "'hallo.article.1', 'test.tools.gap')")}
        assert json.loads(rows["hallo.gap.1"]["data"])["en"] == "The hand's version."
        assert rows["hallo.gap.1"]["hand_edited"] and not rows["hallo.gap.1"]["checked"]
        assert json.loads(rows["hallo.article.1"]["data"])["en"] == "a name"
        assert rows["hallo.article.1"]["checked"] and not rows["hallo.article.1"]["hand_edited"]
        new = rows["test.tools.gap"]
        assert (new["status"], new["owner"], new["level"], new["checked"]) == (
            "published", "repo", "A0", True)
        assert warnings == ["seed conflict: the piece hallo.gap.1 was edited by hand; the "
                            "seed left it (scripts/pieces.py conflicts)"] or (
            "hallo.gap.1" in " ".join(warnings) and len(warnings) == 1)
        topic = raw_db.row("select title_en, rev, hand_edited from public.topics "
                           "where id = 'hallo'")
        assert topic["title_en"] == "Hello there!" and topic["rev"] > before["rev"]
        assert not topic["hand_edited"]
        assert raw_db.val("select piece_id from public.topic_pieces where topic_id = 'hallo' "
                          "order by position desc limit 1") == "test.tools.gap"
        assert raw_db.val("select current_setting('app.pieces_seed', true)") == ""
        # Run twice, it changes nothing more.
        revs = raw_db.rows("select id, rev from public.pieces where topic_id = 'hallo' "
                           "or id like 'hallo.%' order by id")
        raw_db.exec(sql)
        assert raw_db.rows("select id, rev from public.pieces where topic_id = 'hallo' "
                           "or id like 'hallo.%' order by id") == revs
    finally:
        raw_db.exec("rollback")
        raw_db.exec("select set_config('app.pieces_seed', '', false), "
                    "set_config('app.pieces_catalog', '', false)")
    assert raw_db.val("select title_en from public.topics where id = 'hallo'") == "Hello!"


def test_conflicts_names_the_row_and_either_side_can_win(store, raw_db, tmp_path):
    content = tmp_path / "content"
    shutil.copytree(ROOT, content)
    assert run(tools.conflicts(store, catalog(), content=content)) == [
        "no conflicts: no repo row was edited by hand"]
    original = raw_db.val("select data from public.pieces where id = 'cafe.gap.1'")
    try:
        raw_db.exec("update public.pieces set data = jsonb_set(data, '{en}', '\"Mine.\"') "
                    "where id = 'cafe.gap.1'")
        said = run(tools.conflicts(store, catalog(), content=content))
        assert said[0] == "piece cafe.gap.1: edited by hand; differs in: en"
        # The database's version goes into content/, and the mark is cleared.
        said = run(tools.conflicts(store, catalog(), content=content,
                                   keep_mine="cafe.gap.1"))
        assert "now holds the database's version" in said[0]
        kept = json.loads((content / "topics" / "cafe.json").read_text(encoding="utf-8"))
        assert piece(kept, "cafe.gap.1")["data"]["en"] == "Mine."
        assert not raw_db.val("select hand_edited from public.pieces where id = 'cafe.gap.1'")
        # Edited again; this time the repo's version wins.
        raw_db.exec("update public.pieces set data = jsonb_set(data, '{en}', '\"Again.\"') "
                    "where id = 'cafe.gap.1'")
        said = run(tools.conflicts(store, catalog(), take_repo="cafe.gap.1"))
        assert said == ["cafe.gap.1: back to what content/ says"]
        row = raw_db.row("select data, hand_edited, checked_checksum = checksum as live "
                         "from public.pieces where id = 'cafe.gap.1'")
        assert row["data"] == original and not row["hand_edited"] and row["live"]
    finally:
        raw_db.exec("select set_config('app.pieces_seed', 'on', false)")
        raw_db.exec("update public.pieces set data = $1::jsonb, hand_edited = false "
                    "where id = 'cafe.gap.1'", original)
        raw_db.exec("select set_config('app.pieces_seed', '', false)")
    run(tools.check(store, checker(store)))
    assert raw_db.val("select count(*) from public.topics_live") == 28


def test_the_sample_file_is_imported_as_drafts_and_never_published_by_itself(store, raw_db):
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    dry = run(tools.import_file(store, checker(store), lines, BATCH, dry_run=True))
    assert dry[-1] == "dry run: nothing written"
    assert raw_db.val("select count(*) from public.pieces where batch = $1", BATCH) == 0
    said = run(tools.import_file(store, checker(store), lines, BATCH))
    assert "23 lines: 21 taken as drafts, 2 duplicates, 0 refused" in said[0]
    assert "a duplicate of hallo.article.1" in said[0] and "inserted 21 drafts" in said[-1]
    rows = raw_db.rows("select id, status, owner, origin, licence, attribution, sources, "
                       "level::text as level, external_id, hand_edited from public.pieces "
                       "where batch = $1", BATCH)
    assert len(rows) == 21
    assert {(r["status"], r["owner"], r["origin"]) for r in rows} == {
        ("draft", "import", "scraped")}
    assert all(r["id"].startswith("i.test-sample.") and r["licence"] and r["attribution"]
               and r["external_id"] and json.loads(r["sources"]) and not r["hand_edited"]
               for r in rows)
    assert raw_db.val("select count(*) from public.pieces_live where batch = $1", BATCH) == 0
    # The same file again: everything is a duplicate now.
    again = run(tools.import_file(store, checker(store), lines, BATCH))
    assert "0 taken as drafts, 23 duplicates" in again[0] and "inserted 0 drafts" in again[-1]

    # Check, read the report, publish: the two `words` stay drafts (bound, no topic).
    said = run(tools.check(store, checker(store), batch=BATCH))
    assert said[0].startswith("checked 21 pieces (0 with errors),")
    said = run(tools.publish(store, checker(store), batch=BATCH))
    assert said[-1] == "published 19; left as drafts: 2"
    assert raw_db.val("select count(*) from public.pieces_live where batch = $1", BATCH) == 19
    left = raw_db.rows("select type from public.pieces where batch = $1 and status = 'draft'",
                       BATCH)
    assert {r["type"] for r in left} == {"words"}
    # One piece by its id, and retiring it.
    one = raw_db.val("select id from public.pieces where batch = $1 and type = 'gap' limit 1",
                     BATCH)
    assert run(tools.retire(store, one)) == [f"retired {one}"]
    assert raw_db.val("select count(*) from public.pieces_live where id = $1", one) == 0
    # The export puts them in a file of their batch.
    found = run(tools.snapshot_of(store))
    assert len(found.loose) == 21
    assert {snapshot.group_of(p) for p in found.loose.values()} == {BATCH}


def test_a_piece_a_topic_needs_isnt_retired_by_accident(store, raw_db):
    said = run(tools.retire(store, "hallo.gap.1"))
    assert "is needed by hallo" in said[0] and "--force" in said[0]
    assert raw_db.val("select status from public.pieces where id = 'hallo.gap.1'") == (
        "published")
    assert run(tools.retire(store, "test.tools.none")) == ["no piece test.tools.none"]


def test_usage_counts_each_type_version(store):
    said = run(tools.usage(store, catalog()))
    rows = {line.split()[0]: line.split()[1:] for line in said[1:17]}
    # (The topics' gaps and the grammar cards'.)
    assert rows["gap@1"][:4] == ["active", "131", "131", "131"]
    assert rows["grammar.example@1"][:4] == ["active", "52", "52", "52"]
    assert rows["hear_word@1"] == ["active", "4", "4", "4", "0", "4"]
    assert len(rows) == 16 and "retired only when no piece uses it" in said[-1]


def test_check_everything_rewrites_every_report(store, raw_db):
    said = run(tools.check(store, checker(store), everything=True))
    assert said[0] == ("checked 437 pieces (0 with errors), 26 grammar cards (0) and "
                       "28 topics (0)")
    one = run(tools.check(store, checker(store), ids=["hallo.gap.1"]))
    assert one[0] == "checked 1 pieces (0 with errors), 0 grammar cards (0) and 1 topics (0)"
    card = run(tools.check(store, checker(store),
                           ids=["grammar.word_order.verb_second.choice.1"]))
    assert card[0] == "checked 1 pieces (0 with errors), 1 grammar cards (0) and 0 topics (0)"
    assert raw_db.val("select count(*) from public.grammar_cards_live") == 26
    assert raw_db.val("select count(*) from public.topics_live") == 28


def test_the_script_asks_which_database(tmp_path):
    import subprocess
    import sys

    script = Path(__file__).resolve().parents[2] / "scripts" / "pieces.py"
    done = subprocess.run([sys.executable, str(script), "usage"], capture_output=True, text=True)
    assert done.returncode == 2 and "--db local or --db hosted" in done.stdout
    done = subprocess.run([sys.executable, str(script), "template", "article"],
                          capture_output=True, text=True)
    assert done.returncode == 0 and json.loads(done.stdout)["article"] == "das"
    done = subprocess.run([sys.executable, str(script), "seed", "--check"],
                          capture_output=True, text=True)
    assert done.returncode == 0 and "nothing to seed" in done.stdout
