"""The database's own part of the piece catalog
(supabase/migrations/20261218100000 to 20261218100300): what the triggers
keep, refuse and mark when rows are written as the dashboard writes them."""

import json

import pytest

from app.pieces import checks
from app.pieces.catalog import catalog
from tests.test_pieces_models import every_piece, mistakes

GAP = {"sentence": "Ich ___ aus Berlin.", "options": ["komme", "kommst", "kommt"],
       "en": "I come from Berlin."}


def insert(db, data, **columns) -> dict:
    columns = {"type": "gap", **columns}
    names = ", ".join(columns)
    marks = ", ".join(f"${n + 2}" for n in range(len(columns)))
    return db.row(f"insert into public.pieces (data, {names}) values ($1::jsonb, {marks}) "
                  "returning *", json.dumps(data), *columns.values())


def report_of(row) -> dict:
    return json.loads(row["check_report"])


def test_piece_types_is_the_catalog(db):
    rows = {(r["type"], r["v"]): r for r in db.rows("select * from public.piece_types")}
    assert set(rows) == set(catalog().versions)
    for key, t in catalog().versions.items():
        assert json.loads(rows[key]["schema"]) == t.schema
        assert json.loads(rows[key]["meta"]) == t.meta
        assert rows[key]["schema_hash"] == t.schema_hash
        assert rows[key]["status"] == catalog().status(*key)
    assert rows["topic", 1]["category"] == "composition"


def test_a_piece_made_by_hand_is_a_draft_of_mine_with_an_id_and_a_report(db):
    row = insert(db, GAP)
    assert row["id"].startswith("m.gap.") and len(row["id"]) == 16
    assert (row["status"], row["owner"], row["origin"], row["rev"]) == (
        "draft", "manual", "manual", 1)
    assert row["checksum"] and row["checked_checksum"] is None
    assert report_of(row) == {"ok": True, "checked": False, "by": "database", "errors": [],
                              "warnings": []}
    assert not row["hand_edited"]
    assert db.val("select count(*) from public.pieces_live where id = $1", row["id"]) == 0
    assert db.val("select why from public.pieces_problems where id = $1", row["id"]) == (
        "Waiting for its check (a minute or two).")


def test_a_draft_with_errors_is_saved_and_says_what_is_wrong(db):
    row = insert(db, {"sentence": "Ich komme aus Berlin.", "options": ["komme", "kommst"],
                      "hint": "x"})
    report = report_of(row)
    assert not report["ok"] and row["status"] == "draft"
    messages = " ".join(e["message"] for e in report["errors"])
    assert "has less than 3 items" in messages and "hint" in messages
    assert all(e["rule"] == "schema" for e in report["errors"])
    assert db.val("select why from public.pieces_problems where id = $1",
                  row["id"]).startswith("It has errors: ")


def test_publishing_a_piece_with_errors_is_refused_naming_them(db):
    row = insert(db, {"sentence": "Ich ___ aus Berlin.", "options": ["komme", "kommst"]})
    said = db.fails("update public.pieces set status = 'published' where id = $1", row["id"])
    assert "can't be published" in said and "gap@1" in said
    assert "has less than 3 items" in said
    assert "catalog/types/gap/v1/template.json" in said
    assert db.val("select status from public.pieces where id = $1", row["id"]) == "draft"
    # And straight away as published: the same.
    assert "can't be published" in db.fails(
        "insert into public.pieces (type, data, status) values ('gap', '{}'::jsonb, 'published')")


def test_a_published_piece_is_live_only_once_checked_and_goes_off_when_edited(db):
    row = insert(db, GAP)
    db.exec("update public.pieces set status = 'published' where id = $1", row["id"])
    live = "select count(*) from public.pieces_live where id = $1"
    assert db.val(live, row["id"]) == 0  # published, not checked yet

    def check(ok=True):
        db.as_check()
        db.exec("update public.pieces set checked_checksum = checksum, checked_at = now(), "
                "checked_with = 'test', check_report = $2::jsonb where id = $1", row["id"],
                json.dumps({"ok": ok, "checked": True, "by": "backend",
                            "errors": [] if ok else [{"rule": "one_gap", "path": "sentence",
                                                      "message": "no gap"}],
                            "warnings": []}))
        db.as_hand()

    check()
    assert db.val(live, row["id"]) == 1
    # Edited in the dashboard: off the air until checked again.
    db.exec("update public.pieces set data = jsonb_set(data, '{en}', '\"I am from Berlin.\"') "
            "where id = $1", row["id"])
    after = db.row("select * from public.pieces where id = $1", row["id"])
    assert after["rev"] == 2 and after["checksum"] != row["checksum"]
    assert after["checked_checksum"] == row["checksum"]  # the old content's
    assert report_of(after)["checked"] is False
    assert db.val(live, row["id"]) == 0
    check()
    assert db.val(live, row["id"]) == 1
    # A check that finds an error takes it off, and it can't be published again as it is.
    check(ok=False)
    assert db.val(live, row["id"]) == 0
    db.exec("update public.pieces set status = 'draft' where id = $1", row["id"])
    assert "its last check found errors" in db.fails(
        "update public.pieces set status = 'published' where id = $1", row["id"])


def test_the_check_columns_cant_be_set_by_hand(db):
    row = insert(db, GAP)
    db.exec("update public.pieces set checked_checksum = checksum, checked_at = now(), "
            "status = 'published' where id = $1", row["id"])
    assert db.val("select checked_checksum from public.pieces where id = $1", row["id"]) is None
    assert db.val("select count(*) from public.pieces_live where id = $1", row["id"]) == 0


def test_only_the_data_raises_the_rev(db):
    row = insert(db, GAP)
    db.exec("update public.pieces set notes = 'a note', tags = '{a1}' where id = $1", row["id"])
    assert db.val("select rev from public.pieces where id = $1", row["id"]) == 1
    db.exec("update public.pieces set level = 'A1' where id = $1", row["id"])
    after = db.row("select rev, checksum from public.pieces where id = $1", row["id"])
    assert after["rev"] == 1 and after["checksum"] != row["checksum"]  # checked again, same rev
    db.exec("update public.pieces set data = data || '{\"en\": \"x\"}' where id = $1", row["id"])
    assert db.val("select rev from public.pieces where id = $1", row["id"]) == 2


def test_a_piece_keeps_its_id_and_its_type(db):
    row = insert(db, GAP)
    assert "keeps its id" in db.fails("update public.pieces set id = 'other.id' where id = $1",
                                      row["id"])
    assert "never changes its type" in db.fails(
        "update public.pieces set type = 'build' where id = $1", row["id"])
    assert "no piece type" in db.fails(
        "insert into public.pieces (type, data) values ('crossword', '{}'::jsonb)")
    assert "no piece type" in db.fails(
        "insert into public.pieces (type, v, data) values ('gap', 2, '{}'::jsonb)")
    assert "composition" in db.fails(
        "insert into public.pieces (type, data) values ('topic', '{}'::jsonb)")
    assert db.fails("insert into public.pieces (id, type, data) values ('Bad Id', 'gap', "
                    "'{}'::jsonb)")


def test_a_repo_row_changed_by_hand_is_marked_and_the_seed_isnt(db):
    piece = "hallo.gap.1"
    before = db.row("select * from public.pieces where id = $1", piece)
    assert before["owner"] == "repo" and not before["hand_edited"]
    db.exec("update public.pieces set data = jsonb_set(data, '{en}', '\"I am Tom.\"') "
            "where id = $1", piece)
    assert db.val("select hand_edited from public.pieces where id = $1", piece)
    # The seed's own statements leave a hand-edited row alone
    # (`where not hand_edited`); even a write that reaches it keeps the mark.
    db.as_seed()
    db.exec("update public.pieces set data = $2::jsonb where id = $1 and not hand_edited",
            piece, before["data"])
    db.exec("update public.pieces set notes = 'touched' where id = $1", piece)
    kept = db.row("select * from public.pieces where id = $1", piece)
    assert kept["hand_edited"] and kept["checked_checksum"] != kept["checksum"]
    # Told to take it back, the seed clears the mark, and the row is live at once.
    db.exec("update public.pieces set data = $2::jsonb, hand_edited = false where id = $1",
            piece, before["data"])
    after = db.row("select * from public.pieces where id = $1", piece)
    assert not after["hand_edited"] and after["checked_checksum"] == after["checksum"]
    assert after["checksum"] == before["checksum"] and after["rev"] == before["rev"] + 2
    db.as_hand()
    # A note alone doesn't mark it.
    db.exec("update public.pieces set notes = 'looked at' where id = $1", piece)
    assert not db.val("select hand_edited from public.pieces where id = $1", piece)
    # The backend's check doesn't mark it either.
    db.as_check()
    db.exec("update public.pieces set checked_at = now() where id = $1", piece)
    assert not db.val("select hand_edited from public.pieces where id = $1", piece)


def test_the_seed_cant_write_a_piece_that_doesnt_match_its_schema(db):
    db.as_seed()
    assert "doesn't match its type gap@1" in db.fails(
        "insert into public.pieces (id, type, data, owner) values "
        "('x.gap.1', 'gap', '{\"sentence\": \"x\"}'::jsonb, 'repo')")


def test_a_bound_piece_needs_its_topic_and_stays_in_it(db):
    words = db.val("select data from public.pieces where id = 'hallo.words.1'")
    row = insert(db, json.loads(words), type="words")
    assert "belongs to one topic" in db.fails(
        "update public.pieces set status = 'published' where id = $1", row["id"])
    db.exec("update public.pieces set topic_id = 'cafe', status = 'published' where id = $1",
            row["id"])
    assert "belongs to the topic cafe" in db.fails(
        "insert into public.topic_pieces (topic_id, position, piece_id) values "
        "('hallo', 90, $1)", row["id"])
    db.exec("insert into public.topic_pieces (topic_id, position, piece_id) values "
            "('cafe', 90, $1)", row["id"])
    # A free piece goes anywhere.
    gap = insert(db, GAP)
    db.exec("insert into public.topic_pieces (topic_id, position, piece_id) values "
            "('hallo', 91, $1), ('cafe', 91, $1)", gap["id"])


def test_a_topic_changes_rev_with_its_fields_its_composition_and_its_pieces(db):
    def topic():
        return db.row("select * from public.topics where id = 'hallo'")

    start = topic()
    assert start["checked_checksum"] == start["checksum"] and start["status"] == "published"
    assert db.val("select count(*) from public.topics_live where id = 'hallo'") == 1

    # One of its pieces edited: a new rev, the same composition, not marked
    # as edited by hand itself, and off the air until the composition is checked.
    db.exec("update public.pieces set data = jsonb_set(data, '{en}', '\"x\"') "
            "where id = 'hallo.gap.1'")
    edited = topic()
    assert edited["rev"] == start["rev"] + 1
    assert edited["own_checksum"] == start["own_checksum"]
    assert edited["checksum"] != start["checksum"] and not edited["hand_edited"]
    assert db.val("select count(*) from public.topics_live where id = 'hallo'") == 0
    assert db.val("select count(*) from public.topic_steps where topic_id = 'hallo'") == 0

    # Its composition changed by hand: marked.
    gap = insert(db, GAP)
    db.exec("insert into public.topic_pieces (topic_id, position, piece_id, optional) "
            "values ('hallo', 50, $1, true)", gap["id"])
    composed = topic()
    assert composed["rev"] == edited["rev"] + 1 and composed["hand_edited"]
    assert composed["own_checksum"] != edited["own_checksum"]
    db.exec("delete from public.topic_pieces where topic_id = 'hallo' and position = 50")
    assert topic()["own_checksum"] == start["own_checksum"]

    # Its own fields.
    db.exec("update public.topics set title_en = 'Hi!' where id = 'hallo'")
    assert topic()["rev"] == composed["rev"] + 2
    assert "keeps its id" in db.fails("update public.topics set id = 'hello' where id = 'hallo'")


def test_a_new_topic_is_a_draft_checked_against_the_topics_schema(db):
    row = db.row("insert into public.topics (id, position, level, title_de, title_en, blurb_de, "
                 "blurb_en, drawing, minutes, course) values ('markt', 900, 'A1', 'Markt', "
                 "'Market', 'Obst kaufen', 'Buying fruit', 'markt', 4, "
                 "'{\"unit\": 5}'::jsonb) returning *")
    assert (row["status"], row["owner"]) == ("draft", "manual")
    report = report_of(row)
    assert not report["ok"] and "mission" in report["errors"][0]["message"]
    assert "can't be published" in db.fails(
        "update public.topics set status = 'published' where id = 'markt'")
    db.exec("update public.topics set course = null, status = 'published' where id = 'markt'")
    assert db.val("select why from public.topics_problems where id = 'markt'") == (
        "Waiting for its check (a minute or two).")
    # The backend of before reads `topics` whole: a topic that isn't live has no steps.
    assert db.val("select count(*) from public.topic_steps where topic_id = 'markt'") == 0


def test_a_topic_isnt_live_without_a_piece_it_needs_but_is_without_an_optional_one(db):
    db.exec("update public.pieces set status = 'retired' where id = 'hallo.hear_pick.1'")
    assert db.val("select count(*) from public.topics_live where id = 'hallo'") == 1
    assert db.val("select count(*) from public.topic_steps where topic_id = 'hallo'") == 7
    db.exec("update public.pieces set status = 'retired' where id = 'hallo.gap.1'")
    assert db.val("select count(*) from public.topics_live where id = 'hallo'") == 0
    assert db.val("select why from public.topics_problems where id = 'hallo'") == (
        "A piece it needs isn't live: hallo.gap.1")
    assert "violates foreign key" in db.fails(
        "delete from public.pieces where id = 'hallo.gap.1'")


def test_a_retired_type_version_serves_nothing(db):
    db.exec("update public.piece_types set status = 'retired' where type = 'hear_word'")
    assert db.val("select count(*) from public.pieces_live where type = 'hear_word'") == 0
    row = db.row("select id from public.pieces where type = 'hear_word' limit 1")
    db.exec("update public.pieces set status = 'draft' where id = $1", row["id"])
    assert "is retired" in db.fails(
        "update public.pieces set status = 'published' where id = $1", row["id"])


def test_the_stamp_moves_with_any_change(db):
    stamp = db.val("select public.pieces_stamp()")
    assert db.val("select public.pieces_stamp()") == stamp
    row = insert(db, GAP)
    second = db.val("select public.pieces_stamp()")
    assert second != stamp
    db.exec("update public.pieces set data = data || '{\"en\": \"y\"}' where id = $1", row["id"])
    assert db.val("select public.pieces_stamp()") != second


def test_the_api_roles_get_nothing(db):
    for table in ("piece_types", "pieces", "topic_pieces", "pieces_live", "topics_live",
                  "topic_steps", "pieces_problems", "topics_problems",
                  "topic_steps_before_pieces"):
        for role in ("anon", "authenticated"):
            assert not db.val("select has_table_privilege($1, $2, 'select')", role,
                              f"public.{table}"), (table, role)
    for table in ("piece_types", "pieces", "topic_pieces"):
        assert db.val("select relrowsecurity from pg_class where oid = $1::regclass",
                      f"public.{table}")
        assert db.val("select count(*) from pg_policies where tablename = $1", table) == 0


def test_postgres_and_python_agree_on_what_matches_a_schema(db):
    """pg_jsonschema in the trigger and jsonschema in the backend read the
    same files: the same verdict on every example and on a few thousand
    one-mistake variants of today's content."""
    cases = []
    for t in catalog().versions.values():
        for kind in ("valid", "invalid"):
            cases += [(t.type, t.v, e.data) for e in t.examples(kind)]
    for n, (_, kind, data) in enumerate(every_piece()):
        if n % 4 == 0:
            cases += [(kind, 1, variant) for _, variant in mistakes(data)]
    assert len(cases) > 5000
    got = db.rows(
        "select n, extensions.jsonb_matches_schema(t.schema::json, c.data) as ok "
        "from unnest($1::int[], $2::text[], $3::jsonb[]) as c (n, type, data) "
        "join public.piece_types t on t.type = c.type and t.v = 1",
        list(range(len(cases))), [c[0] for c in cases], [json.dumps(c[2]) for c in cases])
    assert len(got) == len(cases)
    apart = [(cases[r["n"]][0], cases[r["n"]][2]) for r in got
             if r["ok"] != (not checks.structure(catalog().get(cases[r["n"]][0], 1).schema,
                                                 cases[r["n"]][2]))]
    assert not apart, apart[:3]
