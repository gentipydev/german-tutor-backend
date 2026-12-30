"""The next call on a real database: one per learner, kept with the
conversation it was agreed in, and read for the greeting until it happened."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.repository import SqlMemoryRepository
from app.core.security import AuthUser
from app.learners.repository import SqlLearnerRepository
from app.tutor.persona import instructions_for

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


def test_after_two_calls_nobody_took_he_offers_none(raw_db, mia, local_sessions):
    learners = SqlLearnerRepository(local_sessions)

    def offers() -> bool:
        return asyncio.run(learners.history(mia)).offer_call

    def agreed(days: float, call_days: float):
        """A conversation `days` ago in which a call `call_days` ago was agreed."""
        s = session(raw_db, mia, NOW - timedelta(days=days))
        raw_db.exec("update public.tutor_sessions set next_call_at = $1 where id = $2",
                    NOW - timedelta(days=call_days), s)
        return s

    assert offers()
    agreed(30.3, 29)
    assert offers()  # one alone says little
    second = agreed(20.3, 19)
    assert not offers()
    # Taken after all, two hours late.
    late = session(raw_db, mia, NOW - timedelta(days=19) + timedelta(hours=2))
    assert offers()
    raw_db.exec("delete from public.tutor_sessions where id = $1", late)
    assert not offers()
    # A cancelled one was not missed.
    raw_db.exec("update public.tutor_sessions set next_call_at = null where id = $1", second)
    assert offers()
    # One that is still to come, or has only just rung, isn't missed yet.
    agreed(1.2, 0.2)
    assert offers()
    # The learner asked for another one and took it: he offers again.
    agreed(10.3, 9)
    assert not offers()
    agreed(5.3, 4)
    session(raw_db, mia, NOW - timedelta(days=4))
    assert offers()


def test_what_was_missed_long_ago_is_forgotten(raw_db, mia, local_sessions):
    for days in (90, 80):
        s = session(raw_db, mia, NOW - timedelta(days=days + 1))
        raw_db.exec("update public.tutor_sessions set next_call_at = $1 where id = $2",
                    NOW - timedelta(days=days), s)
    assert asyncio.run(SqlLearnerRepository(local_sessions).history(mia)).offer_call


def test_two_calls_planned_and_missed_quiet_the_tutor(raw_db, mia, local_sessions):
    """The whole way: planned in the conversation, missed, and in his instructions."""
    memories = SqlMemoryRepository(local_sessions)
    learners = SqlLearnerRepository(local_sessions)

    def told() -> str:
        async def both():
            return (await learners.get_or_create(AuthUser(id=mia)),
                    await learners.history(mia))
        learner, history = asyncio.run(both())
        return instructions_for(learner, history, backend=True, calls=True)

    # (Not a whole number of days apart: on a Friday the second one would be on the Monday to
    # which the app moves the first call, at its time of day, and so take it.)
    for days in (9, 4.2):
        assert "offer once to call" in told()
        then = NOW - timedelta(days=days)
        s = session(raw_db, mia, then)
        # The next one that is planned doesn't take the missed one's time away.
        asyncio.run(memories.plan_call(mia, s, then + timedelta(days=1), then))
    assert "never offer it yourself" in told()
