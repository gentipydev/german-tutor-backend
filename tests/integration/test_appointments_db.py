"""The learner's facts and appointments, on a real database."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from app.appointments.kept import begun, result_kept
from app.appointments.models import Appointment
from app.appointments.repository import SqlAppointments
from app.appointments.situations import BY_ID
from app.brain.repository import SqlMemoryRepository
from app.core.security import AuthUser
from app.facts.models import new_fact
from app.facts.repository import SqlFacts
from app.learners.repository import SqlLearnerRepository

NOW = datetime.now(UTC)


@pytest.fixture
def two(raw_db, local_sessions):
    """Two learners, gone again afterwards."""
    if raw_db.val("select to_regclass('public.appointments')") is None:
        pytest.skip("the local database has no appointments yet: supabase db reset")
    ids = uuid4(), uuid4()
    for who in ids:
        raw_db.exec("insert into auth.users (id) values ($1)", who)
        raw_db.exec("insert into public.learners (id) values ($1)", who)
    yield ids
    for who in ids:
        raw_db.exec("delete from auth.users where id = $1", who)


def appointment(at: datetime, where="bank", i=None, own=False, day_only=False) -> Appointment:
    s = BY_ID[where]
    fact = new_fact("appointment", s.fact_de, NOW, happens_at=at, day_only=day_only, ours=True)
    return Appointment(i or uuid4(), where, fact, s.mission if own else None)


def test_made_read_moved_and_deleted(raw_db, local_sessions, two):
    mia, ben = two
    repo, facts = SqlAppointments(local_sessions), SqlFacts(local_sessions)
    over = appointment(NOW - timedelta(days=1), "arzt")
    first = appointment(NOW + timedelta(days=1), own=True)
    his = appointment(NOW + timedelta(days=1), "kita")

    async def scenario() -> None:
        for who, a in ((mia, over), (mia, first), (ben, his)):
            assert await repo.put(who, a, NOW)
        got = await repo.of(mia, NOW)
        assert [(a.id, a.mission, a.at) for a in got] == [
            (over.id, None, over.at), (first.id, BY_ID["bank"].mission, first.at)]
        # Moved: the same one, at another time.
        moved = appointment(NOW + timedelta(days=4), i=first.id, day_only=True)
        assert await repo.put(mia, moved, NOW)
        # A new one takes the place of the one to come, never of the one that is over.
        new = appointment(NOW + timedelta(days=9), "vermieter")
        assert await repo.put(mia, new, NOW)
        assert [a.id for a in await repo.of(mia, NOW)] == [over.id, new.id]
        assert {f.text_de for f in await facts.of(mia, NOW)} == {
            "Termin beim Arzt", "Termin mit dem Vermieter"}
        # Another's id: nothing is written, and nothing of theirs is lost.
        assert not await repo.put(mia, appointment(NOW + timedelta(days=2), i=his.id), NOW)
        assert [a.id for a in await repo.of(mia, NOW)] == [over.id, new.id]
        assert await repo.get(mia, his.id, NOW) is None
        assert not await repo.delete(mia, his.id)
        assert not await facts.delete(mia, his.fact.id)
        # Asked about once; the first time counts.
        await facts.asked(ben, over.fact.id, NOW)
        await facts.asked(mia, over.fact.id, NOW)
        await facts.asked(mia, over.fact.id, NOW + timedelta(days=1))
        assert (await repo.get(mia, over.id, NOW)).fact.asked_at == NOW
        # The fact and the appointment go together, from either side.
        assert await facts.delete(mia, over.fact.id)
        assert await repo.delete(mia, new.id)
        assert await repo.of(mia, NOW) == [] and await facts.of(mia, NOW) == []
        assert len(await repo.of(ben, NOW)) == 1

    asyncio.run(scenario())


def test_a_call_about_a_letter_stands_beside_the_appointment(raw_db, local_sessions, two):
    mia, _ = two
    repo = SqlAppointments(local_sessions)

    async def scenario() -> None:
        bank = appointment(NOW + timedelta(days=1))
        letter = appointment(NOW + timedelta(days=2), "brief_zahlung", day_only=True)
        for a in (bank, letter):
            assert await repo.put(mia, a, NOW)
        assert [a.id for a in await repo.of(mia, NOW)] == [bank.id, letter.id]
        # Another letter takes the place of the letter alone, whatever kind it is.
        other = appointment(NOW + timedelta(days=3), "brief_termin", day_only=True)
        assert await repo.put(mia, other, NOW)
        assert [a.id for a in await repo.of(mia, NOW)] == [bank.id, other.id]
        kita = appointment(NOW + timedelta(days=4), "kita")
        assert await repo.put(mia, kita, NOW)
        assert [a.id for a in await repo.of(mia, NOW)] == [other.id, kita.id]

    asyncio.run(scenario())


def test_an_appointment_whose_day_alone_is_known_is_over_in_the_evening(
        raw_db, local_sessions, two):
    mia, _ = two
    repo = SqlAppointments(local_sessions)

    async def left(day_only: bool) -> int:
        await repo.put(mia, appointment(NOW - timedelta(hours=2), day_only=day_only), NOW)
        await repo.put(mia, appointment(NOW + timedelta(days=1), "kita"), NOW)
        n = len(await repo.of(mia, NOW))
        for a in await repo.of(mia, NOW):
            await repo.delete(mia, a.id)
        return n

    assert asyncio.run(left(False)) == 2
    assert asyncio.run(left(True)) == 1


def test_two_at_once_leave_one(raw_db, local_sessions, two):
    mia, _ = two
    repo = SqlAppointments(local_sessions)

    async def scenario() -> None:
        await asyncio.gather(*(repo.put(mia, appointment(NOW + timedelta(days=n)), NOW)
                               for n in range(1, 6)))
        assert len(await repo.of(mia, NOW)) == 1

    asyncio.run(scenario())


def test_what_has_expired_goes_and_so_does_a_whole_account(raw_db, local_sessions, two):
    mia, ben = two
    repo, facts = SqlAppointments(local_sessions), SqlFacts(local_sessions)

    async def scenario() -> None:
        await repo.put(mia, appointment(NOW - timedelta(days=13)), NOW)
        await repo.put(ben, appointment(NOW + timedelta(days=1)), NOW)
        later = NOW + timedelta(days=2)
        assert await repo.of(mia, later) == []
        assert await facts.forget_expired(later) >= 1
        await SqlLearnerRepository(local_sessions).delete(ben)
        with pytest.raises(PermissionError):
            await SqlLearnerRepository(local_sessions).get_or_create(AuthUser(id=ben))

    asyncio.run(scenario())
    for who in (mia, ben):
        for table in ("appointments", "learner_facts"):
            assert raw_db.val(f"select count(*) from public.{table} where learner_id = $1",
                              who) == 0


def test_only_the_backend_reads_them(db):
    for table in ("learner_facts", "appointments"):
        for role in ("anon", "authenticated"):
            assert not db.val("select has_table_privilege($1, $2, 'select')", role,
                              f"public.{table}")
        assert db.val("select relrowsecurity from pg_class where oid = $1::regclass",
                      f"public.{table}")


def test_the_review_hears_that_it_was_a_rehearsal(raw_db, local_sessions, two):
    mia, _ = two
    memories = SqlMemoryRepository(local_sessions)

    def stored(result: dict | None):
        return raw_db.val(
            "insert into public.tutor_sessions (learner_id, model, voice, level, mode, "
            "mission_result) values ($1, 'm', 'cedar', 'A1', 'mission', $2) returning id",
            mia, json.dumps(result) if result else None)

    mission = BY_ID["arzt"].mission
    theirs = stored(result_kept(uuid4(), BY_ID["arzt"], mission, [mission.phrases[1].de], 70,
                                round=1, over=False))
    call = stored(result_kept(uuid4(), BY_ID["brief_zahlung"], mission, [], 70, round=3,
                              over=True))
    # The server stopped in the middle of it: only what it began with is there.
    stopped = stored(begun(uuid4(), BY_ID["arzt"], 2) | {"begun": True})
    units = stored({"used": ["Ich hätte gern …"], "turns": 3, "seconds": 70, "done": True})
    for session, rehearsal in ((theirs, "appointment"), (call, "call"),
                               (stopped, "appointment"), (units, None), (stored(None), None)):
        assert asyncio.run(memories.load_session(session)).rehearsal == rehearsal
    assert mission.phrases[1].de not in raw_db.val(
        "select mission_result::text from public.tutor_sessions where id = $1", theirs)


def test_one_made_by_the_first_backend_becomes_an_appointment(raw_db, local_sessions, two):
    """It was stored as a plan: the tutor would ask about it twice."""
    mia, _ = two
    repo, facts = SqlAppointments(local_sessions), SqlFacts(local_sessions)
    a = appointment(NOW + timedelta(days=2))
    old = replace(a, fact=replace(a.fact, kind="plan"))
    move = new_fact("plan", "Zieht um", NOW, happens_at=NOW + timedelta(days=3), day_only=True)
    folder = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
    sql = (folder / "20261224190000_appointment_facts.sql").read_text(encoding="utf-8")

    async def before() -> None:
        assert await repo.put(mia, old, NOW)
        await facts.learn(mia, [move])

    async def after() -> None:
        assert {f.text_de: f.kind for f in await facts.of(mia, NOW)} == {
            a.fact.text_de: "appointment", "Zieht um": "plan"}
        assert [x.id for x in await repo.of(mia, NOW)] == [a.id]

    asyncio.run(before())
    raw_db.exec(sql)
    asyncio.run(after())
