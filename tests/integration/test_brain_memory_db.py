"""The brain's memory on a real database: the evidence of a pattern folded
session by session, what is watched, and the way back of its migration."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.brain.analyzer import Finding
from app.brain.repository import ReviewResult, SqlMemoryRepository

KEY = "case.accusative"
NOW = datetime.now(UTC)


@pytest.fixture
def mia(raw_db, local_sessions):
    """A learner of this test's own, gone with it (what is written through the
    repository is committed)."""
    uid = uuid4()
    raw_db.exec("insert into auth.users (id) values ($1)", uid)
    raw_db.exec("insert into public.learners (id, display_name, level) values ($1, 'Mia', 'A1')",
                uid)
    yield uid
    raw_db.exec("delete from auth.users where id = $1", uid)


def talk(db, who: UUID, days_ago: float, level: str = "A1") -> UUID:
    return db.val(
        "insert into public.tutor_sessions (learner_id, started_at, ended_at, model, voice, "
        "level, analysis_status, analysis_attempts, analysis_at) "
        "values ($1, $2, $2, 'm', 'cedar', $3, 'running', 1, now()) returning id",
        who, NOW - timedelta(days=days_ago), level)


def fold(sessions, db, who: UUID, days_ago: float, *found: Finding, level: str = "A1") -> dict:
    async def go(sid):
        repo = SqlMemoryRepository(sessions)
        await repo.add_findings(sid, who, list(found))
        assert await repo.apply_review(sid, who, ReviewResult("s", "n"), NOW, 1)

    asyncio.run(go(talk(db, who, days_ago, level)))
    return db.row("select * from public.learner_mistakes where learner_id = $1 "
                  "and pattern_key = $2", who, KEY)


SLIP = Finding(1, 0, "mistake", KEY, {"said": "ein Hund", "correct": "einen Hund"}, 0.95, "m")
EXCHANGE = Finding(1, 0, "exchange", None, {"seqs": [1], "right": [KEY]}, None, "m")
USE = Finding(3, 0, "correct_use", KEY, {}, None, "m")


def test_a_pattern_is_mastered_over_days_and_watched_until_then(raw_db, local_sessions, mia):
    repo = SqlMemoryRepository(local_sessions)
    row = fold(local_sessions, raw_db, mia, 20, SLIP)
    assert (row["status"], row["clean_uses"], row["clean_since"]) == ("active", 0, None)
    # Two uses in each: one named in the exchange's row, one a row of its own.
    row = fold(local_sessions, raw_db, mia, 12, EXCHANGE, USE)
    assert (row["status"], row["clean_uses"], row["clean_days"]) == ("improving", 2, 1)
    row = fold(local_sessions, raw_db, mia, 8, EXCHANGE, USE)
    memory = asyncio.run(repo.load(mia))
    assert memory.watched == (KEY,) == asyncio.run(repo.watched(mia))
    assert [p.key for p in memory.improving] == [KEY] and memory.patterns == ()
    row = fold(local_sessions, raw_db, mia, 4, EXCHANGE, USE)
    assert (row["status"], row["clean_uses"], row["clean_days"]) == ("resolved", 6, 3)
    assert row["clean_since"] == NOW - timedelta(days=12)
    assert row["resolved_at"] == NOW and row["recheck_at"] == NOW + timedelta(days=28)
    assert asyncio.run(repo.load(mia)).watched == () == asyncio.run(repo.watched(mia))


def test_a_mastered_pattern_is_watched_again_when_it_is_due(raw_db, local_sessions, mia):
    repo = SqlMemoryRepository(local_sessions)
    for days_ago, found in ((20, (SLIP,)), (12, (EXCHANGE, USE)), (8, (EXCHANGE, USE)),
                            (4, (EXCHANGE, USE))):
        fold(local_sessions, raw_db, mia, days_ago, *found)
    raw_db.exec("update public.learner_mistakes set recheck_at = now() - interval '1 day' "
                "where learner_id = $1", mia)
    memory = asyncio.run(repo.load(mia))
    assert memory.watched == (KEY,) == asyncio.run(repo.watched(mia))
    assert memory.patterns == () == memory.improving  # the prompt says nothing of it


def test_a_pattern_mastered_before_the_evidence_was_kept(raw_db, local_sessions, mia):
    """Rows of the backend before: mastered, no evidence, no date. They stay
    mastered, and are due four weeks after their last change."""
    repo = SqlMemoryRepository(local_sessions)
    raw_db.exec("insert into public.learner_mistakes (learner_id, pattern_key, category, "
                "occurrences, sessions_seen, clean_sessions, status) "
                "values ($1, $2, 'case', 3, 2, 3, 'resolved')", mia, KEY)
    assert asyncio.run(repo.watched(mia)) == ()
    raw_db.exec("alter table public.learner_mistakes disable trigger learner_mistakes_updated_at")
    try:
        raw_db.exec("update public.learner_mistakes set updated_at = now() - interval '29 days' "
                    "where learner_id = $1", mia)
    finally:
        raw_db.exec("alter table public.learner_mistakes enable trigger "
                    "learner_mistakes_updated_at")
    assert asyncio.run(repo.watched(mia)) == (KEY,)
    row = fold(local_sessions, raw_db, mia, 0, EXCHANGE)
    assert row["status"] == "resolved" and row["recheck_at"] > NOW


def test_at_b1_three_conversations_are_enough_as_before(raw_db, local_sessions, mia):
    fold(local_sessions, raw_db, mia, 3, SLIP, level="B1")
    for days_ago in (0.3, 0.2, 0.1):
        row = fold(local_sessions, raw_db, mia, days_ago, USE, level="B1")
    assert (row["status"], row["recheck_at"]) == ("resolved", None)


def test_the_migrations_way_back_leaves_the_table_as_it_was(db):
    text = (__import__("pathlib").Path(__file__).parents[2]
            / "supabase/migrations/20261221170000_rule_evidence.sql").read_text()
    back = "\n".join(line.removeprefix("--").strip() for line in
                     text.split("-- Way back")[1].split("\n\n")[0].splitlines()[1:])
    had = {r["column_name"] for r in db.rows(
        "select column_name from information_schema.columns where table_name = 'learner_mistakes'")}
    db.exec(back)  # (inside the test's transaction, which is rolled back)
    left = {r["column_name"] for r in db.rows(
        "select column_name from information_schema.columns where table_name = 'learner_mistakes'")}
    assert had - left == {"clean_uses", "clean_days", "clean_since", "last_clean_at",
                          "resolved_at", "recheck_at"}


def test_a_rules_practice_is_read_from_the_learners_cards(raw_db, local_sessions, mia):
    from app.course_state.repository import SqlCourseState
    from app.course_state.schemas import CardIn

    state = {"p": {"r": 9, "w": 1, "d": 3, "on": "2026-12-20", "l": "1101111111",
                   "s": 3}}
    repo = SqlCourseState(local_sessions)

    async def go():
        await repo.store_cards(mia, [
            CardIn(key=key, state=s, edited_at=NOW) for key, s in (
                (f"rule:{KEY}", state), ("rule:gender.noun", {"p": {"r": 1, "l": "1"}}),
                (f"g:{KEY}", {"n": 4}), ("word:baecker/brot", {"n": 1}))])
        return await repo.rules(mia)

    rules = asyncio.run(go())
    assert set(rules) == {KEY, "gender.noun"}
    assert rules[KEY].enough and not rules["gender.noun"].enough
