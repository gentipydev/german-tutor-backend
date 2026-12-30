"""Forgetting what was said, on a real database: which conversations are old
enough, what of them goes, and what stays."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.notebook.repository import SqlNotebookRepository
from app.sessions.forget import OWED_FOR, SqlTranscripts
from app.tutor.registry import EMMA

NOW = datetime.now(UTC)
KEEP = timedelta(days=30)
OLD = NOW - KEEP - timedelta(hours=1)
PROMPT = f"{EMMA.opening} a tutor.\nTheir notes: Mia has a dog."


@pytest.fixture
def mia(raw_db):
    """A learner of their own, taken away again with all that is theirs."""
    who = uuid4()
    raw_db.exec("insert into auth.users (id) values ($1)", who)
    raw_db.exec("insert into public.learners (id) values ($1)", who)
    yield who
    raw_db.exec("delete from auth.users where id = $1", who)


def talk(db, who: UUID, ended: datetime | None, status: str | None = "done", *,
         started: datetime | None = None, attempts: int = 1, prompt: str | None = PROMPT,
         analysis_at: datetime | None = None) -> UUID:
    started = started or ended - timedelta(minutes=3)
    sid = db.val(
        "insert into public.tutor_sessions (learner_id, model, voice, level, instructions, "
        "started_at, ended_at, analysis_status, analysis_attempts, analysis_at, recap_de, "
        "title_de, title_en, clean_lines) "
        "values ($1, 'gpt-live-1.1', 'marin', 'A2', $2, $3, $4, $5, $6, $7, 'Du warst in "
        "Berlin.', 'In Berlin', 'In Berlin', '[{\"seqs\": [0], \"speaker\": \"tutor\", "
        "\"text\": \"Hallo Mia!\"}]') returning id", who, prompt, started, ended, status,
        attempts, analysis_at or ended or started)
    db.exec("insert into public.session_turns (session_id, seq, speaker, text) values "
            "($1, 0, 'tutor', 'Hallo Mia!'), ($1, 1, 'learner', 'Ich habe nach Berlin "
            "gefahrt.')", sid)
    db.exec("insert into public.session_findings (session_id, learner_id, turn_seq, kind, "
            "pattern_key, confidence, payload) values ($1, $2, 1, 'mistake', "
            "'tense.perfekt_auxiliary', 0.95, '{\"said\": \"Ich habe nach Berlin gefahrt\", "
            "\"correct\": \"Ich bin nach Berlin gefahren\"}')", sid, who)
    return sid


def words(db, sid: UUID) -> list[str]:
    return [r["text"] for r in db.rows(
        "select text from public.session_turns where session_id = $1 order by seq", sid)]


def forget(sessions, keep: timedelta = KEEP) -> int:
    return asyncio.run(SqlTranscripts(sessions).forget(NOW, keep))


def session(db, sid: UUID) -> dict:
    return db.row("select instructions, analysis_status, recap_de, title_de, "
                  "clean_lines is null as unwritten from public.tutor_sessions where id = $1", sid)


def test_only_what_was_said_goes_and_only_when_it_is_old(raw_db, local_sessions, mia):
    old, fresh = talk(raw_db, mia, OLD), talk(raw_db, mia, NOW - KEEP + timedelta(hours=1))
    untouched = session(raw_db, fresh)
    book = SqlNotebookRepository(local_sessions)
    before = asyncio.run(book.overview(mia, NOW))
    assert forget(local_sessions) >= 1
    assert words(raw_db, old) == ["", ""]
    assert words(raw_db, fresh) == ["Hallo Mia!", "Ich habe nach Berlin gefahrt."]
    # The prompt had the tutor's notes in it; how it starts says whose it was.
    assert session(raw_db, old) == {"instructions": EMMA.opening, "analysis_status": "done",
                                    "recap_de": "Du warst in Berlin.", "title_de": "In Berlin",
                                    "unwritten": True}
    assert not untouched["unwritten"]
    assert session(raw_db, fresh) == untouched

    after = asyncio.run(book.overview(mia, NOW))
    assert (after.conversations, after.seconds) == (before.conversations, before.seconds)
    assert after.conversations == 2
    kept = asyncio.run(book.conversation(mia, old))
    assert kept.turns == [] and kept.clean_lines is None and kept.session.tutor == EMMA.id
    assert [f.payload["said"] for f in kept.findings] == ["Ich habe nach Berlin gefahrt"]
    assert forget(local_sessions) == 0  # nothing is left to forget


def test_a_review_still_owed_holds_it_back_for_a_while(raw_db, local_sessions, mia):
    held = {
        "pending": talk(raw_db, mia, OLD, "pending", attempts=0),
        "tried once": talk(raw_db, mia, OLD, "failed", attempts=1),
        "its server died": talk(raw_db, mia, OLD, "running", attempts=1),
        "at work, the last time": talk(raw_db, mia, OLD, "running", attempts=3,
                                       analysis_at=NOW - timedelta(seconds=5)),
    }
    long_ago = NOW - KEEP - OWED_FOR - timedelta(hours=1)
    working = talk(raw_db, mia, long_ago, "running", attempts=2,
                   analysis_at=NOW - timedelta(seconds=5))
    gone = {
        "no review": talk(raw_db, mia, OLD, None, attempts=0),
        "too short for one": talk(raw_db, mia, OLD, "skipped"),
        "given up": talk(raw_db, mia, OLD, "failed", attempts=3),
        "never came": talk(raw_db, mia, long_ago, "pending", attempts=0),
        "never ended": talk(raw_db, mia, None, None, started=OLD, attempts=0),
    }
    forget(local_sessions)
    assert {k: words(raw_db, sid)[1] != "" for k, sid in held.items()} == dict.fromkeys(held, True)
    assert words(raw_db, working)[1] != ""
    assert {k: words(raw_db, sid) for k, sid in gone.items()} == dict.fromkeys(gone, ["", ""])
    # Nothing is left to review: no review starts on empty lines.
    assert session(raw_db, gone["never came"])["analysis_status"] == "skipped"
    assert session(raw_db, gone["given up"])["analysis_status"] == "failed"
    assert session(raw_db, gone["no review"])["analysis_status"] is None


def test_the_prompt_goes_also_alone_and_with_an_unknown_start(raw_db, local_sessions, mia):
    odd = talk(raw_db, mia, OLD, prompt="Mia has a dog.")
    without = talk(raw_db, mia, OLD, prompt=None)
    silent = talk(raw_db, mia, OLD)  # nobody said a word
    raw_db.exec("delete from public.session_turns where session_id = $1", silent)
    forget(local_sessions)
    assert session(raw_db, silent)["instructions"] == EMMA.opening
    assert session(raw_db, odd)["instructions"] is None
    assert session(raw_db, without)["instructions"] is None
    assert words(raw_db, without) == ["", ""]
    assert forget(local_sessions) == 0


def test_more_than_one_batch(raw_db, local_sessions, mia, monkeypatch):
    monkeypatch.setattr("app.sessions.forget.BATCH", 2)
    old = [talk(raw_db, mia, OLD - timedelta(days=n)) for n in range(5)]
    assert forget(local_sessions) >= 5
    assert all(words(raw_db, sid) == ["", ""] for sid in old)
