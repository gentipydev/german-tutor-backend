"""What the tutor remembers of a learner's life, on a real database."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.facts.models import Fact, new_fact
from app.facts.repository import MOST_KEPT, SqlFacts

NOW = datetime.now(UTC)


@pytest.fixture
def two(raw_db, local_sessions):
    """Two learners, gone again afterwards."""
    if raw_db.val("select to_regclass('public.learner_facts')") is None:
        pytest.skip("the local database has no facts yet: supabase db reset")
    ids = uuid4(), uuid4()
    for who in ids:
        raw_db.exec("insert into auth.users (id) values ($1)", who)
        raw_db.exec("insert into public.learners (id) values ($1)", who)
    yield ids
    for who in ids:
        raw_db.exec("delete from auth.users where id = $1", who)


def likes(text: str, minute: int = 0) -> Fact:
    return new_fact("likes", text, NOW + timedelta(minutes=minute))


def test_kept_replaced_and_asked(local_sessions, two):
    mia, ben = two
    facts = SqlFacts(local_sessions)
    cafe = new_fact("work", "Arbeitet in einem Café", NOW)
    visit = new_fact("plan", "Bekommt Besuch", NOW, happens_at=NOW + timedelta(days=2),
                     day_only=True)
    theirs = new_fact("appointment", "Termin beim Arzt", NOW, happens_at=NOW + timedelta(days=1),
                      ours=True)
    bakery = new_fact("work", "Arbeitet in einer Bäckerei", NOW + timedelta(minutes=5))

    async def scenario() -> None:
        await facts.learn(mia, [cafe, visit, theirs])
        await facts.learn(ben, [likes("Kocht gern")])
        # Another's fact and an appointment can't be replaced this way.
        bens = (await facts.of(ben, NOW))[0]
        await facts.learn(mia, [bakery], [cafe.id, theirs.id, bens.id])
        mine = {f.id: f for f in await facts.of(mia, NOW)}
        assert set(mine) == {bakery.id, visit.id, theirs.id}
        assert (mine[visit.id].happens_at, mine[visit.id].day_only) == (visit.happens_at, True)
        assert [f.text_de for f in await facts.of(ben, NOW)] == ["Kocht gern"]
        await facts.asked(mia, bakery.id, NOW)
        assert {f.id: f.asked_at for f in await facts.of(mia, NOW)}[bakery.id] == NOW

    asyncio.run(scenario())


def test_the_oldest_go_when_it_gets_too_much_but_no_appointment(local_sessions, two):
    mia, ben = two
    facts = SqlFacts(local_sessions)
    theirs = new_fact("appointment", "Termin bei der Bank", NOW - timedelta(days=1),
                      happens_at=NOW + timedelta(days=1), ours=True)

    async def scenario() -> None:
        await facts.learn(ben, [likes("Kocht gern", -99)])
        await facts.learn(mia, [theirs, *(likes(f"Mag Nummer {n}", n) for n in range(MOST_KEPT))])
        await facts.learn(mia, [likes("Mag Tee", 98), likes("Mag Brot", 99)])
        left = {f.text_de for f in await facts.of(mia, NOW)}
        assert len(left) == MOST_KEPT + 1
        assert {"Termin bei der Bank", "Mag Tee", "Mag Brot", "Mag Nummer 2"} <= left
        assert not {"Mag Nummer 0", "Mag Nummer 1"} & left
        assert len(await facts.of(ben, NOW)) == 1

    asyncio.run(scenario())


def test_an_account_that_is_gone_is_remembered_nowhere(raw_db, local_sessions, two):
    mia, _ = two
    raw_db.exec("delete from auth.users where id = $1", mia)
    asyncio.run(SqlFacts(local_sessions).learn(mia, [likes("Kocht gern")]))
    assert raw_db.val("select count(*) from public.learner_facts where learner_id = $1", mia) == 0
