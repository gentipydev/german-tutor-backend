"""The piece catalog's four migrations on data shaped like production's:
forward, back (each header's own way back, as written there), and forward
again. No learner row changes either way; the backend of before reads the
same steps afterwards.

It resets the local database, so it only runs when asked:

    PIECES_DB_RESET=1 uv run pytest tests/integration/test_pieces_move.py
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.integration import shape

ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = ROOT / "supabase" / "migrations"
BEFORE = "20261217130000"  # the last migration before the piece catalog
NEW = sorted(p for p in MIGRATIONS.glob("*.sql") if p.name[:14] > BEFORE)

pytestmark = pytest.mark.skipif(not os.environ.get("PIECES_DB_RESET"),
                                reason="resets the local database: PIECES_DB_RESET=1")


def way_back(path: Path) -> str:
    """The way back as the migration's header gives it: the indented lines
    after "Way back"."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith("-- Way back"))
    out = []
    for line in lines[start + 1:]:
        if line.startswith("--   "):
            out.append(line[2:])
        elif out or not line.startswith("--"):
            break
    assert out, path.name
    return "\n".join(out)


def steps(db, table="topic_steps") -> list[tuple]:
    return [tuple(r.values()) for r in db.rows(
        f"select topic_id, position, kind, content::text from public.{table} "
        "order by topic_id, position")]


def topics(db) -> list[tuple]:
    return [tuple(r.values()) for r in db.rows(
        "select id, position, level::text, title_de, title_en, blurb_de, blurb_en, drawing, "
        "minutes, course::text from public.topics order by position")]


def test_forward_back_and_forward_again_no_learner_row_changes(raw_db):
    done = subprocess.run(["supabase", "db", "reset", "--version", BEFORE], cwd=ROOT,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    raw_db.close()
    db = type(raw_db)()  # the reset restarted the database: connect again
    try:
        assert db.val("select to_regclass('public.pieces')") is None
        shape.fill(db)
        learners, old_steps, old_topics = shape.snapshot(db), steps(db), topics(db)
        assert len(old_steps) == 281 and len(old_topics) == 28
        assert learners["learner_course_cards"][0] > 300
        assert all(n > 0 for n, _ in learners.values())

        def forward():
            for path in NEW:
                db.exec(path.read_text(encoding="utf-8"))
                db.exec("insert into supabase_migrations.schema_migrations (version) "
                        "values ($1) on conflict do nothing", path.name[:14])

        forward()
        assert [p.name[:14] for p in NEW][:4] == ["20261218100000", "20261218100100",
                                                  "20261218100200", "20261218100300"]
        # No learner row changed, and the backend of before reads the same steps
        # and topics through the view.
        assert shape.snapshot(db) == learners
        assert steps(db) == old_steps == steps(db, "topic_steps_before_pieces")
        assert topics(db) == old_topics
        assert db.val("select count(*) from public.pieces_live") == 281 + 156
        assert db.val("select count(*) from public.topics_live") == 28
        assert db.val("select count(*) from public.grammar_cards_live") == 26
        assert [p.name[:14] for p in NEW][4:] == ["20261218110000", "20261218110100"]
        assert db.val("select relkind from pg_class where oid = 'public.topic_steps'::regclass"
                      ) == b"v"
        # Something made in the dashboard since, and an edit to a repo piece.
        db.exec("insert into public.pieces (type, data) values ('gap', '{}'::jsonb)")
        db.exec("select set_config('app.pieces_seed', 'on', false)")
        db.exec("update public.pieces set data = jsonb_set(data, '{en}', '\"Edited.\"') "
                "where id = 'hallo.gap.1'")
        db.exec("select set_config('app.pieces_seed', '', false)")

        for path in reversed(NEW):
            db.exec(way_back(path))
        assert db.val("select to_regclass('public.pieces')") is None
        assert db.val("select to_regclass('public.piece_types')") is None
        assert db.val("select to_regclass('public.grammar_cards')") is None
        assert db.val("select relkind from pg_class where oid = 'public.topic_steps'::regclass"
                      ) == b"r"
        assert shape.snapshot(db) == learners
        assert topics(db) == old_topics
        back = steps(db)
        edited = [(a, b) for a, b in zip(old_steps, back) if a != b]
        assert len(back) == 281 and len(edited) == 1  # the edit is kept, nothing else moved
        assert edited[0][1][:3] == ("hallo", edited[0][0][1], "gap")
        assert '"Edited."' in edited[0][1][3]
        assert db.val("select count(*) from supabase_migrations.schema_migrations "
                      "where version > $1", BEFORE) == 0
        columns = {r["column_name"] for r in db.rows(
            "select column_name from information_schema.columns where table_schema = 'public' "
            "and table_name = 'topics'")}
        assert not columns & {"status", "owner", "rev", "checksum", "check_report"}

        db.exec("update public.topic_steps set content = jsonb_set(content, '{en}', "
                "'\"My name is Tom.\"') where topic_id = 'hallo' and kind = 'gap'")
        assert steps(db) == old_steps
        forward()
        assert shape.snapshot(db) == learners
        assert steps(db) == old_steps and topics(db) == old_topics
    finally:
        db.close()
        raw_db.__init__()  # the fixture closes this one
