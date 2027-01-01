"""The exam letter on a real database: handed in once, marked once, its mistakes in the
learner's memory, and no conversation out of it."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.mastery import OVER_DAYS
from app.brain.memory import Example
from app.brain.repository import SqlMemoryRepository
from app.core.idempotency import Idem, KeyReused, fingerprint
from app.learners.repository import SqlLearnerRepository
from app.learners.schemas import CefrLevel, Learner
from app.letters.marking import Marked, TaskPoint, sheet_of
from app.letters.repository import (
    LEFT_BEHIND,
    MAX_ATTEMPTS,
    NewLetter,
    NoneLeft,
    SqlLetters,
)
from app.notebook.repository import SqlNotebookRepository
from app.sessions.forget import SqlTranscripts
from tests.letters.conftest import LETTER, review

NOW = datetime.now(UTC)
LATE = NOW + LEFT_BEHIND + timedelta(minutes=1)


@pytest.fixture
def two(raw_db, local_sessions):
    """Two learners, gone again afterwards."""
    if raw_db.val("select to_regclass('public.letters')") is None:
        pytest.skip("the local database has no letters yet: supabase db reset")
    ids = uuid4(), uuid4()
    for who in ids:
        raw_db.exec("insert into auth.users (id) values ($1)", who)
        raw_db.exec("insert into public.learners (id, level) values ($1, 'A2')", who)
    yield tuple(Learner(id=i, level=CefrLevel.A2) for i in ids)
    for who in ids:
        raw_db.exec("delete from auth.users where id = $1", who)


def idem(who: Learner, key: str, text: str = LETTER) -> Idem:
    return Idem(who.id, key, fingerprint("POST", "/me/letters", {"text": text}))


def hand_in(repo: SqlLetters, who: Learner, key: str = "letter-0001", most: int = 1,
            text: str = LETTER, at: datetime = NOW):
    return repo.hand_in(who.id, NewLetter("kurs", text, 900), idem(who, key, text), most, at)


def a_result() -> Marked:
    points = [TaskPoint(point=p, done="clear") for p in "abcd"]
    return Marked(sheet=sheet_of(review(), points, LETTER), points=points, marks=[], slips={
        "case.dative_preposition": [Example("mit mein Sohn", "mit meinem Sohn")]})


def test_handed_in_once_and_marked_once(raw_db, local_sessions, two):
    mia, ben = two
    repo = SqlLetters(local_sessions)

    async def scenario() -> None:
        got = await asyncio.gather(*(hand_in(repo, mia) for _ in range(4)))
        assert len({x.id for x, _ in got}) == 1 and sum(new for _, new in got) == 1
        letter = got[0][0]
        with pytest.raises(KeyReused):
            await hand_in(repo, mia, text="Etwas anderes")
        with pytest.raises(NoneLeft):
            await hand_in(repo, mia, "letter-0002")
        assert await repo.one(ben.id, letter.id) is None and await repo.all(ben.id) == []

        claims = await asyncio.gather(*(repo.claim(letter.id, NOW) for _ in range(3)))
        (held,) = [c for c in claims if c]
        assert (held.status, held.attempts, held.body) == ("marking", 1, LETTER)
        assert await repo.keep(held, OVER_DAYS, a_result(), NOW)
        assert not await repo.keep(held, OVER_DAYS, a_result(), NOW)  # once
        (mine,) = await repo.all(mia.id)
        assert (mine.status, mine.marked_at, mine.sheet["part"]) == ("marked", NOW, "letter")
        assert mine.points[0] == {"point": "a", "done": "clear", "said": None, "better": None}

        # The tutor knows the mistake, not the sentence: it is made up for the task. The
        # learner finds it in the notebook. No conversation comes out of a letter.
        memory = await SqlMemoryRepository(local_sessions).load(mia.id)
        (pattern,) = memory.patterns
        assert (pattern.key, pattern.occurrences) == ("case.dative_preposition", 1)
        assert pattern.examples == ()
        assert memory.sessions == 0 and memory.last_summary is None
        history = await SqlLearnerRepository(local_sessions).history(mia.id)
        assert history.sessions == 0
        page = await SqlNotebookRepository(local_sessions).overview(mia.id, NOW)
        assert page.conversations == 0
        (mistake,) = page.mistakes
        assert [e["correct"] for e in mistake.examples] == ["mit meinem Sohn"]

    asyncio.run(scenario())
    kept = raw_db.val("select response::text from public.idempotency_keys "
                      "where learner_id = $1 and key = 'letter-0001'", mia.id)
    assert "letter" in kept and "Berger" not in kept  # (the id alone, no words)
    assert raw_db.val("select last_session_id from public.learner_mistakes "
                      "where learner_id = $1", mia.id) is None


def test_several_at_once_and_only_one_left(local_sessions, two):
    mia, _ = two
    repo = SqlLetters(local_sessions)

    async def scenario() -> None:
        got = await asyncio.gather(
            *(hand_in(repo, mia, f"letter-000{i}", text=f"{LETTER} {i}") for i in range(4)),
            return_exceptions=True)
        assert sum(isinstance(x, NoneLeft) for x in got) == 3

    asyncio.run(scenario())


def test_one_left_behind_or_not_marked(local_sessions, two):
    mia, _ = two
    repo = SqlLetters(local_sessions)

    async def scenario() -> None:
        letter, _ = await hand_in(repo, mia)
        first = await repo.claim(letter.id, NOW)
        assert not [x for x in await repo.left_behind(NOW) if x[0] == letter.id]
        ((_, whose),) = [x for x in await repo.left_behind(LATE) if x[0] == letter.id]
        assert (whose.id, whose.level) == (mia.id, CefrLevel.A2)
        second = await repo.claim(letter.id, LATE)
        assert second.attempts == 2
        # The first try comes back: too late.
        assert not await repo.keep(first, OVER_DAYS, a_result(), LATE)
        await repo.give_back(first, "failed", LATE)
        assert (await repo.one(mia.id, letter.id)).status == "marking"
        await repo.give_back(second, "failed", LATE)
        assert (await repo.one(mia.id, letter.id)).status == "failed"
        # It can be asked for again, by its learner alone.
        assert not await repo.again(uuid4(), letter.id, LATE)
        assert await repo.again(mia.id, letter.id, LATE)
        third = await repo.claim(letter.id, LATE)
        assert third.attempts == 3 and await repo.keep(third, OVER_DAYS, a_result(), LATE)

    asyncio.run(scenario())


def test_one_out_of_tries_is_given_up_and_costs_nothing(raw_db, local_sessions, two):
    mia, _ = two
    repo = SqlLetters(local_sessions)

    async def scenario() -> None:
        letter, _ = await hand_in(repo, mia)
        for _ in range(MAX_ATTEMPTS - 1):
            await repo.give_back(await repo.claim(letter.id, NOW), "waiting", NOW)
        last = await repo.claim(letter.id, NOW)
        assert last.attempts == MAX_ATTEMPTS
        await repo.left_behind(NOW)  # (still at work)
        assert (await repo.one(mia.id, letter.id)).status == "marking"
        assert letter.id not in {x for x, _ in await repo.left_behind(LATE)}
        given_up = await repo.one(mia.id, letter.id)
        assert (given_up.status, given_up.body) == ("failed", LETTER)
        assert not await repo.again(mia.id, letter.id, LATE)
        await hand_in(repo, mia, "letter-0002", text=LETTER + " Neu.")  # (the free one)

    asyncio.run(scenario())


def test_its_words_are_forgotten_and_the_result_stays(local_sessions, two):
    mia, _ = two
    repo = SqlLetters(local_sessions)
    long_ago = NOW - timedelta(days=100)

    async def scenario() -> None:
        first, _ = await hand_in(repo, mia, most=5, at=long_ago)
        assert await repo.keep(await repo.claim(first.id, long_ago), OVER_DAYS, a_result(),
                               long_ago)
        second, _ = await hand_in(repo, mia, "letter-0002", most=5, text=LETTER + " Neu.")
        await SqlTranscripts(local_sessions).forget(NOW, timedelta(days=90))
        old, new = await repo.one(mia.id, first.id), await repo.one(mia.id, second.id)
        assert (old.body, old.status) == ("", "marked") and old.sheet["criteria"]
        assert new.body == LETTER + " Neu."

    asyncio.run(scenario())


def test_only_the_backend_reads_them(raw_db, two):
    assert raw_db.val("select relrowsecurity from pg_class "
                      "where oid = 'public.letters'::regclass")
    for role in ("anon", "authenticated"):
        assert not raw_db.val(
            "select has_table_privilege($1, 'public.letters', 'select')", role)
