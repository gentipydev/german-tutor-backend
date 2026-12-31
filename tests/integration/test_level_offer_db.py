"""Suggested levels on a real database: which talks count, and answers that come at the
same moment."""

import asyncio
from datetime import UTC, datetime, timedelta
from itertools import count
from uuid import uuid4

import pytest

from app.brain.review import SPOKE_AT
from app.core.idempotency import Idem, fingerprint
from app.facts.forget import notes_statement
from app.learners.repository import SqlLearnerRepository
from app.learners.schemas import CefrLevel, Learner, LearnerPatch, LevelStep
from app.level_offer.rules import MIN_TURNS, REMEMBERED, offer_for
from app.level_offer.talks import SqlLevelTalks

NOW = datetime.now(UTC)
KEYS = count()


@pytest.fixture
def two(raw_db, local_sessions):
    """Two learners at A1 since fifty days ago, gone again afterwards."""
    ids, since = (uuid4(), uuid4()), NOW - timedelta(days=50)
    for who in ids:
        raw_db.exec("insert into auth.users (id) values ($1)", who)
        raw_db.exec("insert into public.learners (id, level, edited_at) values "
                    "($1, 'A1', jsonb_build_object('level', $2::text))", who, since.isoformat())
    yield tuple(Learner(id=i, level=CefrLevel.A1, edited_at={"level": since}) for i in ids)
    for who in ids:
        raw_db.exec("delete from auth.users where id = $1", who)


@pytest.fixture
def talk(raw_db):
    def add(who: Learner, days: float, heard: str | None = "A2", *, turns: int = MIN_TURNS,
            mode: str = "free", level: str = "A1", status: str = "done") -> datetime:
        """A talk so many days ago, as the review leaves it."""
        at = NOW - timedelta(days=days)
        notes = "Ask about the cat." + (f" {SPOKE_AT.format(level=heard)}" if heard else "")
        sid = raw_db.val(
            "insert into public.tutor_sessions (learner_id, started_at, ended_at, model, voice, "
            "level, mode, analysis_status, notes_for_next_time) values "
            "($1, $2, $2::timestamptz + interval '9 minutes', 'm', 'cedar', $3, $4, $5, $6) "
            "returning id", who.id, at, level, mode, status, notes)
        # (The tutor speaks, too, and more often.)
        raw_db.exec("insert into public.session_turns (session_id, seq, speaker, text) "
                    "select $1, i, case when i % 3 = 0 then 'learner' else 'tutor' end, 'Ja.' "
                    "from generate_series(1, $2 * 3) i", sid, turns)
        return at
    return add


def last(sessions, who: Learner, now: datetime = NOW) -> list[tuple]:
    return [(t.at, t.level.value) for t in asyncio.run(SqlLevelTalks(sessions).last(who, now))]


def test_the_last_three_that_count(two, talk, local_sessions):
    mia, ben = two
    assert last(local_sessions, mia) == []
    oldest = talk(mia, 9, "B1")
    first, second, third = talk(mia, 7, "A2"), talk(mia, 5, "B2"), talk(mia, 3, "C2")
    talk(ben, 1, "A0")
    assert last(local_sessions, mia) == [(third, "C2"), (second, "B2"), (first, "A2")]
    assert last(local_sessions, ben) != [] and oldest not in dict(last(local_sessions, ben))


@pytest.mark.parametrize("not_this_one", [
    {"turns": MIN_TURNS - 1},
    {"heard": None},  # no clear level
    {"mode": "mission"}, {"mode": "exam"}, {"mode": "text"},
    {"level": "A2"},  # held at another level
    {"status": "failed"}, {"status": "pending"}, {"status": "skipped"},
    {"days": REMEMBERED / timedelta(days=1) + 0.1},
])
def test_what_does_not_count_breaks_no_row(two, talk, local_sessions, not_this_one):
    mia, _ = two
    whole = [(talk(mia, days), "A2") for days in (1, 3)]
    talk(mia, **{"days": 2, "heard": "A0"} | not_this_one)
    assert last(local_sessions, mia) == whole
    whole.append((talk(mia, REMEMBERED / timedelta(days=1) - 0.1), "A2"))
    assert last(local_sessions, mia) == whole
    now = NOW + timedelta(minutes=1)
    assert offer_for(mia, asyncio.run(SqlLevelTalks(local_sessions).last(mia, now)), now)


def test_only_talks_since_the_level_was_set(two, talk, local_sessions):
    mia, _ = two
    talks = [talk(mia, days) for days in (1, 3, 5)]
    for hours, left in ((71, 1), (73, 2)):  # an hour before the talk three days ago, or after
        there = mia.model_copy(update={"edited_at": {"level": NOW - timedelta(hours=hours)}})
        assert [at for at, _ in last(local_sessions, there)] == talks[:left]
    # Nobody knows since when: all that is remembered.
    assert len(last(local_sessions, mia.model_copy(update={"edited_at": {}}))) == 3


def test_what_they_delete_leaves_the_level_they_spoke_at(two, talk, raw_db, local_sessions):
    mia, _ = two
    talks = [(talk(mia, days), "A2") for days in (1, 3, 5)]

    async def deletes() -> None:
        async with local_sessions() as db, db.begin():
            await db.execute(notes_statement(mia.id))

    asyncio.run(deletes())
    assert raw_db.val("select count(*) from public.tutor_sessions where learner_id = $1 "
                      "and notes_for_next_time ilike '%cat%'", mia.id) == 0
    assert last(local_sessions, mia) == talks


def test_answers_at_the_same_moment_count_once(two, talk, local_sessions, raw_db):
    """The same question on two phones, each answer with its own key."""
    mia, _ = two
    learners = SqlLearnerRepository(local_sessions)

    def sends(taken: bool):
        name = mia.offered(LevelStep.UP, CefrLevel.A2).name
        body = {"preferences": {"level_offer": {"offer": name, "taken": taken}}} | (
            {"level": "A2", "level_source": "tutor"} if taken else {})
        idem = Idem(mia.id, f"answer-{next(KEYS)}", fingerprint("PATCH", "/v1/me", body))
        return learners.update(mia.id, LearnerPatch.model_validate(body), idem=idem)

    async def at_once(*taken: bool) -> list[Learner]:
        return await asyncio.gather(*(sends(t) for t in taken))

    after = asyncio.run(at_once(False, False, False, False))
    assert {len(a.noes(LevelStep.UP)) for a in after} == {1}
    kept = asyncio.run(learners.update(mia.id, LearnerPatch(topics=["food"])))
    assert len(kept.noes(LevelStep.UP)) == 1 and kept.level == "A1"

    raw_db.exec("update public.learners set preferences = '{}' where id = $1", mia.id)
    after = asyncio.run(at_once(True, False, True, False))
    assert len({(a.level, a.preferences.level_offer.taken) for a in after}) == 1
    source = raw_db.val("select level_source from public.learners where id = $1", mia.id)
    assert (after[0].level, source) in (("A2", "tutor"), ("A1", "default"))
