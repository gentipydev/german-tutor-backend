"""The week's minutes and the one running call per learner on a real database:
calls started together, each on its own connection, as from several phones or
several server processes."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.api.routes import live as live_route
from app.brain.repository import SqlMemoryRepository
from app.learners.models import LearnerRow
from app.learners.schemas import Learner
from app.live.relay import session_start
from app.notebook.repository import SqlNotebookRepository
from app.sessions.allowance import SqlCallLog, allowance_for, open_call, week_of
from app.sessions.length import lasted, seconds_of
from app.sessions.models import TutorSessionRow
from app.sessions.recorder import SessionRecorder, session_row
from tests.conftest import settings
from tests.test_weekly_minutes import Server, until, with_gpt_live

NOW = datetime.now(UTC)


@pytest.fixture
def mia(raw_db, local_sessions):
    """A learner of this test's own, gone with it."""
    uid = uuid4()
    raw_db.exec("insert into auth.users (id) values ($1)", uid)
    raw_db.exec("insert into public.learners (id, display_name, level) values ($1, 'Mia', 'A1')",
                uid)
    yield Learner(id=uid, display_name="Mia", level="A1")
    raw_db.exec("delete from auth.users where id = $1", uid)


@pytest.fixture
def log(local_sessions) -> SqlCallLog:
    return SqlCallLog(local_sessions, 900)


def past_call(db, who: UUID, started: datetime, *, ended: datetime | None = None,
              billed: float | None = None) -> UUID:
    return db.val(
        "insert into public.tutor_sessions (learner_id, started_at, ended_at, model, voice, "
        "level, billed_seconds) values ($1, $2, $3, 'm', 'cedar', 'A1', $4) returning id",
        who, started, ended, billed)


def row_for(who: Learner) -> dict:
    return session_row(who, session_start(settings(), who), topic_id=None, mode="free",
                       review=True)


def opening(log: SqlCallLog, who: Learner, **row):
    return open_call(settings(), log, who, "free", row_for(who) | row)


def rows(db, who: Learner) -> list[dict]:
    return db.rows("select * from public.tutor_sessions where learner_id = $1 "
                   "order by started_at", who.id)


def test_the_database_counts_the_week_and_the_day_as_the_rules_say(raw_db, mia, log):
    week = week_of(mia, NOW)
    past_call(raw_db, mia.id, week.starts - timedelta(minutes=5), ended=week.starts, billed=300)
    past_call(raw_db, mia.id, week.starts, ended=week.starts + timedelta(seconds=100), billed=100)
    past_call(raw_db, mia.id, week.day_starts, ended=week.day_starts + timedelta(seconds=50))
    a = asyncio.run(allowance_for(settings(), log, mia, lambda: NOW))
    assert (a.left_seconds, a.today_seconds) in (
        (450, 50), (450, 150))  # (on a Monday the first of the week is today's too)
    assert a.today_seconds == (150 if week.starts == week.day_starts else 50)


@pytest.mark.parametrize(("ended", "billed", "seconds"), [
    (585, 767, 585), (585, 400, 400), (585, None, 585), (None, 312.5, 312.5), (None, None, None),
    (0, 12, 0), (585, 0, 0)])
def test_the_database_and_python_agree_how_long_a_call_was(raw_db, mia, local_sessions, ended,
                                                           billed, seconds):
    began = NOW - timedelta(hours=3)
    end = None if ended is None else began + timedelta(seconds=ended)
    sid = past_call(raw_db, mia.id, began, ended=end, billed=billed)

    async def read() -> float | None:
        async with local_sessions() as db:
            return await db.scalar(select(seconds_of()).where(TutorSessionRow.id == sid))

    found = asyncio.run(read())
    assert lasted(began, end, billed) == seconds == (None if found is None else float(found))
    notebook = asyncio.run(SqlNotebookRepository(local_sessions).overview(mia.id, NOW))
    assert notebook.seconds == 0  # nothing was said in it: no conversation
    memory = asyncio.run(SqlMemoryRepository(local_sessions).load(mia.id))
    assert memory.minutes == round((seconds or 0) / 60, 1)


@pytest.mark.parametrize("ago", [timedelta(minutes=2), timedelta(hours=5)])
def test_writing_uses_no_minutes_and_no_call_ends_it(raw_db, mia, log, ago):
    """Neither while they write nor afterwards, however long it was."""
    week = week_of(mia, NOW)
    write = ("insert into public.tutor_sessions (learner_id, started_at, ended_at, model, "
             "voice, level, mode) values ($1, $2, $3, 'm', 'none', 'A1', 'text') returning id")
    raw_db.val(write, mia.id, week.day_starts, week.day_starts + timedelta(hours=2))
    # (One is open at a time: the index tutor_sessions_writing.)
    writing = raw_db.val(write, mia.id, NOW - ago, None)

    a = asyncio.run(allowance_for(settings(), log, mia, lambda: NOW))
    assert (a.left_seconds, a.today_seconds) == (600, 0)
    opened = asyncio.run(opening(log, mia))
    assert opened.plan.limit_seconds == 600
    assert raw_db.val("select ended_at from public.tutor_sessions where id = $1",
                      writing) is None
    assert asyncio.run(log.call(mia.id, writing)) is None
    assert asyncio.run(log.call(mia.id, opened.session_id)) is not None


def test_calls_started_together_leave_one_running(raw_db, mia, log):
    async def together():
        return await asyncio.gather(*(opening(log, mia) for _ in range(8)))

    opened = asyncio.run(together())
    assert all(o.plan is not None and o.session_id is not None for o in opened)
    found = rows(raw_db, mia)
    assert len(found) == 8
    [running] = [r for r in found if r["ended_at"] is None]
    assert running["end_reason"] is None
    assert {r["end_reason"] for r in found if r is not running} == {"client"}


def test_calls_started_together_wait_for_each_other(raw_db, mia, log, local_sessions):
    """While one is being decided the next one waits, and then counts it."""
    async def go():
        async with local_sessions() as db, db.begin():
            await db.execute(select(LearnerRow.id).where(LearnerRow.id == mia.id)
                             .with_for_update(key_share=True))
            waiting = asyncio.create_task(opening(log, mia))
            await asyncio.sleep(0.3)
            assert not waiting.done()
        return await asyncio.wait_for(waiting, 5)

    assert asyncio.run(go()).session_id is not None


def test_two_learners_dont_wait_for_each_other_or_end_each_others_calls(
        raw_db, mia, log, local_sessions):
    tom = Learner(id=uuid4(), display_name="Tom", level="A1")
    raw_db.exec("insert into auth.users (id) values ($1)", tom.id)
    raw_db.exec("insert into public.learners (id, display_name, level) values ($1, 'Tom', 'A1')",
                tom.id)

    async def go():
        async with local_sessions() as db, db.begin():
            await db.execute(select(LearnerRow.id).where(LearnerRow.id == mia.id)
                             .with_for_update(key_share=True))
            toms = await asyncio.wait_for(opening(log, tom), 5)
        await opening(log, mia)
        return toms

    try:
        assert asyncio.run(go()).session_id is not None
        assert [r["ended_at"] for r in rows(raw_db, tom)] == [None]
    finally:
        raw_db.exec("delete from auth.users where id = $1", tom.id)


def test_a_newer_call_counts_the_running_one_and_ends_it(raw_db, mia, log):
    older = past_call(raw_db, mia.id, datetime.now(UTC) - timedelta(minutes=4), billed=200)
    opened = asyncio.run(opening(log, mia))
    # By the clock: its last count of billed seconds may be a while ago. (A week
    # that began less than 4 minutes ago has none of it.)
    if week_of(mia, datetime.now(UTC)).starts < NOW - timedelta(minutes=5):
        assert 355 <= opened.plan.limit_seconds <= 360
    was = raw_db.row("select * from public.tutor_sessions where id = $1", older)
    assert was["ended_at"] is not None and was["end_reason"] == "client"
    assert was["billed_seconds"] == 200
    new = raw_db.row("select * from public.tutor_sessions where id = $1", opened.session_id)
    assert new["limit_seconds"] == opened.plan.limit_seconds and new["ended_at"] is None
    assert new["analysis_status"] == "pending" and new["instructions"]


def test_a_call_that_may_not_start_writes_nothing(raw_db, mia, log):
    past_call(raw_db, mia.id, datetime.now(UTC) - timedelta(seconds=590), billed=590)
    opened = asyncio.run(opening(log, mia))
    assert opened.plan is None and opened.session_id is None
    [running] = rows(raw_db, mia)
    assert running["ended_at"] is None  # the running one goes on


def test_a_call_cut_off_long_ago_keeps_its_minute(raw_db, mia, log):
    """Ending it now would count it by the clock: hours."""
    cut = past_call(raw_db, mia.id, datetime.now(UTC) - timedelta(hours=1))
    asyncio.run(opening(log, mia))
    assert raw_db.val("select ended_at from public.tutor_sessions where id = $1", cut) is None


def test_a_call_that_cant_be_written_starts_with_what_is_left(raw_db, mia, log):
    """The count was read, so its limit holds; the call itself isn't recorded."""
    past_call(raw_db, mia.id, datetime.now(UTC) - timedelta(seconds=400), ended=datetime.now(UTC),
              billed=520)
    opened = asyncio.run(opening(log, mia, model=None))
    assert opened.plan.limit_seconds == 200 and opened.session_id is None
    assert len(rows(raw_db, mia)) == 1


@pytest.mark.parametrize("talking", [True, False])
def test_a_running_call_notices_that_a_newer_one_took_its_place(raw_db, mia, log,
                                                                local_sessions, talking):
    """As in another server process: only the database tells it."""
    async def go() -> list[str]:
        noticed: list[str] = []
        first = await opening(log, mia)
        recorder = SessionRecorder(local_sessions, first.session_id, flush_every=0.05)
        await recorder.start(lambda: noticed.append("replaced"))
        await asyncio.sleep(0.2)
        assert noticed == []
        await opening(log, mia)
        for n in range(4):
            if talking:
                recorder.observe(json.dumps({"type": "session.usage.updated",
                                             "usage": {"seconds": n + 1}}))
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.1)
        await recorder.finish("client")
        return noticed

    assert asyncio.run(go()) == ["replaced"]
    older, newer = rows(raw_db, mia)
    assert older["end_reason"] == "client" and newer["ended_at"] is None


def test_two_server_processes_keep_one_call_running(raw_db, mia, log, local_sessions):
    """Calls started together on both: one is left, and it alone goes on."""
    def recorders(learner, start_event, call):
        return SessionRecorder(local_sessions, call.session_id, flush_every=0.05)

    async def test(port: int) -> None:
        servers = [Server(port, log, recorders) for _ in range(2)]
        started = [servers[n % 2].call(mia) for n in range(6)]
        await until(lambda: sum(task.done() for _, task in started) == 5)
        await asyncio.sleep(0.3)
        [(phone, last)] = [(p, t) for p, t in started if not t.done()]
        assert phone.kinds() == ["call.limits", "session.started"]
        assert all(p.kinds()[-1] == "call.end" for p, t in started if t.done())
        [running] = [r for r in await asyncio.to_thread(rows, raw_db, mia)
                     if r["ended_at"] is None]
        assert str(running["id"]) == phone.got[0]["session_id"]
        last.cancel()
        await asyncio.gather(last, return_exceptions=True)

    with_gpt_live(test)
    assert all(r["ended_at"] is not None for r in rows(raw_db, mia))


def test_a_call_that_didnt_wait_for_the_database_is_recorded_too(raw_db, mia, log,
                                                                  local_sessions, monkeypatch):
    """It starts after LOAD_TIMEOUT; its row comes when the database does, with
    what was used meanwhile, and gets its end."""
    monkeypatch.setattr(live_route, "LOAD_TIMEOUT", 0.1)

    def recorders(learner, start_event, call):
        return SessionRecorder(local_sessions, call.session_id, flush_every=0.05,
                               opening=call.opening)

    async def test(port: int) -> None:
        server = Server(port, log, recorders)
        async with local_sessions() as db, db.begin():  # what holds the database up
            await db.execute(select(LearnerRow.id).where(LearnerRow.id == mia.id)
                             .with_for_update(key_share=True))
            phone, call = server.call(mia)
            await until(lambda: "session.started" in phone.kinds())
            await asyncio.sleep(0.2)
            assert await asyncio.to_thread(rows, raw_db, mia) == []
        await asyncio.sleep(0.3)
        [row] = await asyncio.to_thread(rows, raw_db, mia)
        assert str(row["id"]) == phone.got[0]["session_id"] and row["ended_at"] is None
        assert row["upstream_session_id"]
        call.cancel()
        await asyncio.gather(call, return_exceptions=True)

    with_gpt_live(test)
    [row] = rows(raw_db, mia)
    assert row["ended_at"] is not None


def test_a_recorder_without_a_row_writes_nothing(raw_db, mia, local_sessions):
    async def go() -> None:
        recorder = SessionRecorder(local_sessions, None, flush_every=0.01)
        await recorder.start(lambda: None)
        recorder.observe('{"type": "session.usage.updated", "usage": {"seconds": 3}}')
        await asyncio.sleep(0.05)
        await recorder.finish("client")

    asyncio.run(go())
    assert rows(raw_db, mia) == []
