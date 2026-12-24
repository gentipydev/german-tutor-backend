"""The next call on a real database: one per learner, kept with the
conversation it was agreed in, and read for the greeting until it happened."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.repository import SqlMemoryRepository
from app.learners.repository import SqlLearnerRepository

NOW = datetime.now(UTC)


@pytest.fixture
def mia(raw_db, local_sessions):
    uid = uuid4()
    raw_db.exec("insert into auth.users (id) values ($1)", uid)
    raw_db.exec("insert into public.learners (id, level) values ($1, 'A1')", uid)
    yield uid
    raw_db.exec("delete from auth.users where id = $1", uid)


def session(db, who, started):
    return db.val("insert into public.tutor_sessions (learner_id, started_at, model, voice, "
                  "level) values ($1, $2, 'm', 'cedar', 'A1') returning id", who, started)


def test_the_last_agreed_call_counts_until_it_happens(raw_db, mia, local_sessions):
    memories = SqlMemoryRepository(local_sessions)
    learners = SqlLearnerRepository(local_sessions)
    at = NOW + timedelta(hours=3)

    def agreed():
        h = asyncio.run(learners.history(mia))
        return h.call_at, h.call_question

    first = session(raw_db, mia, NOW - timedelta(hours=2))
    asyncio.run(memories.plan_call(mia, first, NOW + timedelta(days=2), NOW))
    second = session(raw_db, mia, NOW - timedelta(hours=1))
    asyncio.run(memories.plan_call(mia, second, at, NOW))
    asyncio.run(memories.call_question(second, "Wie war das Kino?"))
    assert agreed() == (at, "Wie war das Kino?")
    assert raw_db.val("select next_call_at from public.tutor_sessions where id = $1",
                      first) is None

    def just(now=NOW):
        found = asyncio.run(learners.just_agreed(mia, now))
        return found and (found.at, found.question)

    # What the app asks right after the conversation it was agreed in.
    assert just() == (at, "Wie war das Kino?")
    assert just(now=at) is None

    third = session(raw_db, mia, at)
    assert agreed() == (None, None)
    assert just() is None  # their last conversation agreed on none
    raw_db.exec("delete from public.tutor_sessions where id = $1", third)

    asyncio.run(memories.plan_call(mia, second, None, NOW))
    asyncio.run(memories.call_question(second, "Zu spät?"))  # cancelled meanwhile
    assert agreed() == (None, None)
    assert raw_db.val("select next_question from public.tutor_sessions where id = $1",
                      second) is None
