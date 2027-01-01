"""The brain's memory on a real database: the evidence of a pattern folded
session by session, what is watched, and the way back of its migration."""

import asyncio
import random
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.brain.analyzer import Finding
from app.brain.catalog import KEYS
from app.brain.mastery import MasteryRule, rule_for, standing
from app.brain.models import LearnerMistakeRow
from app.brain.repository import ReviewResult, SqlMemoryRepository, state_of, watched_of
from app.learners.schemas import Learner
from app.notebook.repository import SqlNotebookRepository
from tests.conftest import settings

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


def rule_at(level: str, **kw):
    return rule_for(settings(**kw), Learner(id=uuid4(), level=level))


def fold(sessions, db, who: UUID, days_ago: float, *found: Finding, level: str = "A1",
         rule: MasteryRule | None = None) -> dict:
    """One talk and its review (`rule`: what it takes; else that of `level`)."""
    async def go(sid):
        repo = SqlMemoryRepository(sessions)
        await repo.add_findings(sid, who, list(found))
        assert await repo.apply_review(sid, who, ReviewResult("s", "n"), NOW, 1,
                                       rule or rule_at(level))

    asyncio.run(go(talk(db, who, days_ago, level)))
    return db.row("select * from public.learner_mistakes where learner_id = $1 "
                  "and pattern_key = $2", who, KEY)


SLIP = Finding(1, 0, "mistake", KEY, {"said": "ein Hund", "correct": "einen Hund"}, 0.95, "m")
EXCHANGE = Finding(1, 0, "exchange", None, {"seqs": [1], "right": [KEY]}, None, "m")
USE = Finding(3, 0, "correct_use", KEY, {}, None, "m")


def by_evidence(row) -> str:
    return standing(SimpleNamespace(**dict(row)))


def test_a_mistake_the_review_confirmed_is_marked_and_not_remembered(raw_db, local_sessions, mia):
    repo, sid = SqlMemoryRepository(local_sessions), talk(raw_db, mia, 1)
    unsure = [Finding(1, i, "mistake", KEY, {"said": "ein Hund", "correct": "einen Hund"}, sure, "m")
              for i, sure in enumerate((0.78, 0.7))]

    async def go():
        await repo.add_findings(sid, mia, unsure)
        first, _ = (await repo.load_session(sid)).findings
        assert await repo.apply_review(sid, mia, ReviewResult("s", "n", confirmed=[first.id]),
                                       NOW, 1, None)
        return (await repo.load_session(sid)).findings

    first, second = asyncio.run(go())
    assert first.payload == {"said": "ein Hund", "correct": "einen Hund", "confirmed": True}
    assert "confirmed" not in second.payload and not (first.rejected or second.rejected)
    assert raw_db.val("select count(*) from public.learner_mistakes where learner_id = $1", mia) == 0


def test_a_word_is_kept_with_the_meaning_the_review_gave_it(raw_db, local_sessions, mia):
    repo, sid = SqlMemoryRepository(local_sessions), talk(raw_db, mia, 1)
    found = [Finding(1, i, "word", None, {"lemma": lemma, "pos": "verb", "article": None,
                                          "gloss": gloss, "source": "asked"}, None, "m")
             for i, (lemma, gloss) in enumerate((("scheinen", "to seem"), ("backen", "to bake")))]

    async def go():
        await repo.add_findings(sid, mia, found)
        first, _ = (await repo.load_session(sid)).findings
        assert await repo.apply_review(
            sid, mia, ReviewResult("s", "n", meanings={first.id: "to shine"}), NOW, 1, None)
        return [f.payload["gloss"] for f in (await repo.load_session(sid)).findings]

    assert asyncio.run(go()) == ["to shine", "to bake"]
    assert {w["lemma"]: w["gloss"] for w in raw_db.rows(
        "select lemma, gloss from public.learner_words where learner_id = $1", mia)} == {
        "scheinen": "to shine", "backen": "to bake"}


def test_the_title_and_the_clean_lines_come_with_the_recap(raw_db, local_sessions, mia):
    """And without them the column is empty: the notebook then goes by the rules."""
    repo, book = SqlMemoryRepository(local_sessions), SqlNotebookRepository(local_sessions)
    lines = [{"seqs": [0, 2], "speaker": "learner", "text": "Ich spiele „Schach“."}]
    first, second = (talk(raw_db, mia, days) for days in (2, 1))
    raw_db.exec("insert into public.session_turns (session_id, seq, speaker, text, start_ms, "
                "end_ms) values ($1, 0, 'learner', 'Ich spiele', 0, 900), ($1, 1, 'tutor', "
                "'Mhm.', 950, 1000), ($1, 2, 'learner', 'Schach', null, null)", first)
    raw_db.exec("insert into public.session_turns (session_id, seq, speaker, text) "
                "values ($1, 0, 'learner', 'Hallo')", second)

    async def go():
        for sid, result in ((first, ReviewResult("s", "n", recap_de="Du spielst Schach.",
                                                 title_de="Schach", title_en="Chess",
                                                 clean_lines=lines)),
                            (second, ReviewResult("s", "n"))):
            assert await repo.apply_review(sid, mia, result, NOW, 1, None)
        return [await book.conversation(mia, sid) for sid in (first, second)]

    clean, bare = asyncio.run(go())
    assert (clean.session.title_de, clean.session.title_en) == ("Schach", "Chess")
    assert clean.clean_lines == lines
    assert [(t.seq, t.start_ms, t.end_ms) for t in clean.turns] == [
        (0, 0, 900), (1, 950, 1000), (2, None, None)]
    assert (bare.session.title_de, bare.clean_lines) == (None, None)
    assert [r["empty"] for r in raw_db.rows(
        "select clean_lines is null as empty from public.tutor_sessions where learner_id = $1 "
        "order by started_at", mia)] == [False, True]


def test_a_pattern_is_mastered_over_days_and_watched_until_then(raw_db, local_sessions, mia):
    repo = SqlMemoryRepository(local_sessions)
    row = fold(local_sessions, raw_db, mia, 20, SLIP)
    assert (row["status"], row["clean_uses"], row["clean_since"]) == ("active", 0, None)
    assert row["slipped_at"] == NOW - timedelta(days=20)
    # Two uses in each: one named in the exchange's row, one a row of its own.
    row = fold(local_sessions, raw_db, mia, 12, EXCHANGE, USE)
    assert (by_evidence(row), row["clean_uses"], row["clean_days"]) == ("improving", 2, 1)
    # The old count goes by the row of its own alone.
    assert (row["status"], row["clean_sessions"], row["correct_uses"]) == ("improving", 1, 1)
    row = fold(local_sessions, raw_db, mia, 8, EXCHANGE, EXCHANGE)
    assert (row["clean_uses"], row["clean_sessions"]) == (3, 1)
    memory = asyncio.run(repo.load(mia))
    assert memory.watched == (KEY,) == asyncio.run(repo.watched(mia))
    assert [p.key for p in memory.improving] == [KEY] and memory.patterns == ()
    row = fold(local_sessions, raw_db, mia, 4, EXCHANGE, USE)
    assert by_evidence(row) == "improving"  # five uses
    row = fold(local_sessions, raw_db, mia, 4, EXCHANGE, USE)
    assert (by_evidence(row), row["clean_uses"], row["clean_days"]) == ("resolved", 7, 3)
    assert row["clean_since"] == NOW - timedelta(days=12)
    assert row["resolved_at"] == NOW and row["recheck_at"] == NOW + timedelta(days=28)
    assert asyncio.run(repo.load(mia)).watched == () == asyncio.run(repo.watched(mia))


def test_a_slip_folded_by_the_server_of_before_ends_the_evidence(raw_db, local_sessions, mia):
    """It runs beside the new one until the deploy, and after going back."""
    for days_ago, found in ((20, (SLIP,)), (12, (EXCHANGE, USE)), (8, (EXCHANGE, USE)),
                            (4, (EXCHANGE, USE))):
        row = fold(local_sessions, raw_db, mia, days_ago, *found)
    assert by_evidence(row) == "resolved"
    raw_db.exec("update public.learner_mistakes set occurrences = occurrences + 1, "
                "sessions_seen = sessions_seen + 1, clean_sessions = 0, status = 'active', "
                "last_seen_at = now() where learner_id = $1", mia)
    assert asyncio.run(SqlMemoryRepository(local_sessions).watched(mia)) == (KEY,)
    row = fold(local_sessions, raw_db, mia, 1, EXCHANGE, USE)
    assert (by_evidence(row), row["clean_uses"], row["clean_days"]) == ("improving", 2, 1)


def test_the_database_and_the_code_watch_the_same_patterns(raw_db, local_sessions, mia):
    """`watched_statement` says in SQL what `mastery.mastered` says in Python."""
    from sqlalchemy import select

    rng, repo = random.Random(3), SqlMemoryRepository(local_sessions)
    whens = [None, NOW - timedelta(days=40), NOW - timedelta(days=5), NOW + timedelta(days=9)]

    async def rows():
        async with local_sessions() as db:
            return (await db.scalars(select(LearnerMistakeRow).where(
                LearnerMistakeRow.learner_id == mia))).all()

    seen = set()
    for _ in range(12):
        raw_db.exec("delete from public.learner_mistakes where learner_id = $1", mia)
        for key in KEYS:
            raw_db.exec(
                "insert into public.learner_mistakes (learner_id, pattern_key, category, "
                "occurrences, status, slipped_at, last_clean_at, clean_after, resolved_at, "
                "recheck_at, updated_at, last_seen_at) "
                "values ($1, $2, $3, 2, $4, $5, $6, $7, $8, $9, $10, $11)", mia, key,
                key.split(".")[0], rng.choice(["active", "improving", "resolved"]),
                rng.choice(whens), rng.choice(whens), rng.choice([None, 1, 2, 2]),
                rng.choice(whens), rng.choice(whens), rng.choice(whens[1:]),
                NOW - timedelta(minutes=rng.randrange(10**5)))
        mine = [state_of(r) for r in asyncio.run(rows())]
        watched = asyncio.run(repo.watched(mia))
        assert watched == watched_of(mine, datetime.now(UTC))
        assert asyncio.run(repo.load(mia)).watched == watched
        seen |= {len(watched)}
    assert len(seen) > 3  # (they aren't all alike)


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
    assert by_evidence(row) == "resolved" == row["status"] and row["recheck_at"] > NOW
    assert row["last_clean_at"] is None  # it keeps its mark as it was


def test_at_b1_three_conversations_are_enough_as_before(raw_db, local_sessions, mia):
    fold(local_sessions, raw_db, mia, 3, SLIP, level="B1")
    for days_ago in (0.3, 0.2, 0.1):
        row = fold(local_sessions, raw_db, mia, days_ago, USE, level="B1")
    assert (row["status"], row["recheck_at"], row["last_clean_at"]) == ("resolved", None, None)
    # The course comes to B1: it keeps its mark, and is looked at again when it is due.
    with_course = rule_at("B1", course_levels="A0,A1,A2,B1")
    row = fold(local_sessions, raw_db, mia, 0.05, EXCHANGE, level="B1", rule=with_course)
    assert by_evidence(row) == "resolved" == row["status"] and row["last_clean_at"] is None


def test_at_b1_with_the_course_a_pattern_is_mastered_over_days(raw_db, local_sessions, mia):
    rule = rule_at("B1", course_levels="A0,A1,A2,B1")
    for days_ago, found, shown in ((20, SLIP, "active"), (12, USE, "improving"),
                                   (8, USE, "improving"), (4, USE, "resolved")):
        row = fold(local_sessions, raw_db, mia, days_ago, found, EXCHANGE, level="B1",
                   rule=rule)
        assert by_evidence(row) == shown
    assert (row["clean_uses"], row["clean_days"]) == (6, 3)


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
    assert had - left == {"slipped_at", "clean_uses", "clean_days", "clean_since",
                          "last_clean_at", "clean_after", "resolved_at", "recheck_at",
                          "counted_at"}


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
