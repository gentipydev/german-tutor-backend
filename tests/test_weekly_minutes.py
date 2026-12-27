"""Ten free live minutes a week (2026-12-22): the learner's week, what their
plan gives them, what an app from before the week still reads, and one running
call per learner. The same rules on a real Postgres:
tests/integration/test_one_call_db.py."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import websockets
from sqlalchemy.dialects import postgresql

from app.api.routes import live as live_route
from app.brain.repository import InMemoryMemories
from app.content.topics import ContentCache
from app.learners.repository import InMemoryLearners
from app.learners.schemas import CefrLevel, Learner
from app.live.relay import relay
from app.live.running import RunningCalls
from app.sessions.allowance import (
    CallLog,
    InMemoryCallLog,
    LivePlan,
    LoggedCall,
    Used,
    allowance_for,
    allowance_of,
    live_plan_of,
    open_call,
    used_statement,
    week_of,
)
from app.topics.repository import InMemoryTopics
from tests.conftest import MemoryRecorder, bearer, make_token, settings
from tests.test_live_delegation import START, STARTED, App, Live

TUESDAY = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
MONDAY = datetime(2026, 12, 21, tzinfo=UTC)
NEXT_MONDAY = datetime(2026, 12, 28, tzinfo=UTC)

# What an app from before the week reads, and gives up on if one is missing
# (lib/course/allowance.dart, LiveAllowance.fromJson).
OLD_FIELDS = {"limited": bool, "daily_seconds": int, "used_seconds": int,
              "left_seconds": int, "min_call_seconds": int, "mission_seconds": int,
              "free_seconds": int, "resets_at": str}


def learner(level=CefrLevel.A1, **kw) -> Learner:
    return Learner(id=uuid4(), display_name="Mia", level=level, **kw)


def ended(who: UUID, at: datetime, seconds: float) -> LoggedCall:
    return LoggedCall(who, at, at + timedelta(seconds=seconds), seconds)


# ---- The week ----------------------------------------------------------------

def test_the_week_starts_on_monday_at_midnight():
    week = week_of(learner(), TUESDAY)
    assert (week.starts, week.renews) == (MONDAY, NEXT_MONDAY)
    assert (week.today, week.day_starts) == (date(2026, 12, 22), datetime(2026, 12, 22, tzinfo=UTC))


def test_sunday_night_and_monday_morning_are_two_weeks():
    last = week_of(learner(), NEXT_MONDAY - timedelta(seconds=1))
    first = week_of(learner(), NEXT_MONDAY)
    assert (last.starts, last.renews) == (MONDAY, NEXT_MONDAY)
    assert (first.starts, first.renews) == (NEXT_MONDAY, NEXT_MONDAY + timedelta(days=7))


@pytest.mark.parametrize("zone,starts", [
    # Sunday 23:30 UTC: Monday already in Berlin and Auckland, Sunday in New York.
    ("Europe/Berlin", datetime(2026, 12, 27, 23, tzinfo=UTC)),
    ("Pacific/Auckland", datetime(2026, 12, 27, 11, tzinfo=UTC)),
    ("America/New_York", datetime(2026, 12, 21, 5, tzinfo=UTC)),
    (None, MONDAY),
    ("Nowhere/Else", MONDAY),
])
def test_the_week_is_the_learners_own(zone, starts):
    now = datetime(2026, 12, 27, 23, 30, tzinfo=UTC)
    assert week_of(learner(timezone=zone), now).starts == starts


@pytest.mark.parametrize("now,hours", [
    (datetime(2027, 3, 28, 12, tzinfo=UTC), 167),  # the clocks go forward that Sunday
    (datetime(2027, 10, 31, 12, tzinfo=UTC), 169),  # and back
])
def test_a_week_with_a_clock_change_still_ends_at_midnight(now, hours):
    week = week_of(learner(timezone="Europe/Berlin"), now)
    assert week.renews - week.starts == timedelta(hours=hours)


# ---- What a plan gives -----------------------------------------------------------

def test_everyone_has_the_free_plan_and_its_minutes_are_a_setting(monkeypatch):
    assert live_plan_of(settings(), learner()) == LivePlan("free", 600, "week")
    monkeypatch.setenv("FREE_WEEKLY_LIVE_SECONDS", "900")
    monkeypatch.setenv("DAILY_LIVE_SECONDS", "60")  # the old name counts for nothing
    assert live_plan_of(settings(), learner()).seconds == 900


def test_another_plan_brings_its_own_minutes(monkeypatch):
    """Everything asks live_plan_of: a paid plan is added there alone."""
    monkeypatch.setattr("app.sessions.allowance.live_plan_of",
                        lambda settings, learner: LivePlan("plus", 3600))
    who = learner()
    log = InMemoryCallLog(calls=[ended(who.id, TUESDAY - timedelta(hours=1), 600)])
    a = asyncio.run(allowance_for(settings(), log, who, lambda: TUESDAY))
    assert (a.plan, a.period_seconds, a.left_seconds) == ("plus", 3600, 3000)
    assert a.daily_seconds == 3600 and a.can_start


# ---- The allowance ---------------------------------------------------------------

def test_the_week_counts_every_call_since_monday_and_today_on_its_own():
    who = learner()
    log = InMemoryCallLog(calls=[
        ended(who.id, MONDAY - timedelta(minutes=10), 300),  # last week, Sunday night
        ended(who.id, MONDAY, 100),  # Monday, at midnight
        ended(who.id, TUESDAY - timedelta(hours=2), 50),  # today
        ended(uuid4(), TUESDAY - timedelta(hours=1), 400),  # someone else's
    ])
    a = asyncio.run(allowance_for(settings(), log, who, lambda: TUESDAY))
    assert (a.period_seconds, a.left_seconds, a.today_seconds) == (600, 450, 50)
    assert (a.plan, a.period, a.today) == ("free", "week", date(2026, 12, 22))
    assert (a.period_starts_at, a.renews_at) == (MONDAY, NEXT_MONDAY)


def test_used_up_on_tuesday_stays_used_up_until_monday():
    who = learner(timezone="Europe/Berlin")
    log = InMemoryCallLog(calls=[ended(who.id, TUESDAY, 600)])

    def at(now: datetime):
        return asyncio.run(allowance_for(settings(), log, who, lambda: now))

    for now in (TUESDAY + timedelta(hours=1), TUESDAY + timedelta(days=1),
                datetime(2026, 12, 27, 22, 59, tzinfo=UTC)):  # Sunday, 23:59 in Berlin
        assert not at(now).can_start and at(now).left_seconds == 0
    monday = at(datetime(2026, 12, 27, 23, 0, tzinfo=UTC))
    assert monday.can_start and monday.left_seconds == 600


def test_an_older_app_reads_what_it_always_read(client, calls):
    sub = uuid4()
    a = client.get("/v1/me/allowance", headers=bearer(make_token(sub))).json()
    assert {k: type(a[k]) for k in OLD_FIELDS} == OLD_FIELDS


def test_an_older_apps_day_is_not_filled_with_the_week():
    """It adds `used_seconds` to the daily goal and the days in a row, so that
    stays today's; and it reminds the learner at `resets_at` at the earliest:
    never in the night to Monday."""
    who = learner(timezone="Europe/Berlin")
    a = allowance_of(settings(), who, Used(period=400, today=120.4), TUESDAY)
    assert (a.daily_seconds, a.used_seconds, a.left_seconds) == (600, 120, 200)
    assert a.today_seconds == 120
    assert a.renews_at == datetime(2026, 12, 27, 23, tzinfo=UTC)
    assert a.resets_at == datetime(2026, 12, 28, 7, tzinfo=UTC)  # 8 o'clock in Berlin


def test_the_count_names_the_learner_and_the_week():
    who = uuid4()
    text = str(used_statement(who, week_of(learner(), TUESDAY), TUESDAY, 900).compile(
        dialect=postgresql.dialect()))
    where = text.rsplit("WHERE", 1)[1]
    assert "tutor_sessions.learner_id = " in where and "tutor_sessions.started_at >= " in where
    assert "UPDATE" not in text and "INSERT" not in text


# ---- One running call per learner --------------------------------------------------

def open_at(log: InMemoryCallLog, who: Learner, now: datetime, mode="free"):
    return asyncio.run(open_call(settings(), log, who, mode, {}, lambda: now))


def test_calls_started_together_share_one_allowance():
    who = learner()
    log = InMemoryCallLog(calls=[ended(who.id, TUESDAY - timedelta(hours=1), 300)])
    opened = [open_at(log, who, TUESDAY + timedelta(milliseconds=n)) for n in range(5)]
    assert all(o.plan is not None and o.plan.limit_seconds == 300 for o in opened)
    running = [c for c in log.calls if c.ended_at is None]
    assert len(running) == 1 and running[0] is log.calls[-1]


def test_a_newer_call_gets_what_the_older_one_has_left():
    who = learner()
    log = InMemoryCallLog()
    open_at(log, who, TUESDAY)
    opened = open_at(log, who, TUESDAY + timedelta(minutes=4))
    assert opened.plan.limit_seconds == 360 and opened.allowance.left_seconds == 360
    assert log.calls[0].ended_at == TUESDAY + timedelta(minutes=4)


def test_a_call_that_may_not_start_leaves_the_running_one_alone():
    who = learner()
    log = InMemoryCallLog()
    open_at(log, who, TUESDAY)
    opened = open_at(log, who, TUESDAY + timedelta(minutes=9, seconds=30))
    assert opened.plan is None and opened.session_id is None
    assert len(log.calls) == 1 and log.calls[0].ended_at is None


def test_another_learners_call_goes_on():
    log = InMemoryCallLog()
    open_at(log, learner(), TUESDAY)
    open_at(log, learner(), TUESDAY)
    assert [c.ended_at for c in log.calls] == [None, None]


def test_a_level_without_limits_has_one_running_call_too():
    who = learner(CefrLevel.B1)
    log = InMemoryCallLog()
    s = settings(call_limit_levels="A0,A1,A2")
    for n in range(2):
        opened = asyncio.run(open_call(s, log, who, "free", {},
                                       lambda n=n: TUESDAY + timedelta(minutes=n)))
        assert opened.plan is not None and not opened.plan.limited
    assert [c.ended_at is None for c in log.calls] == [False, True]


class Phone:
    """The app's connection, as the route sees it. It never hangs up."""

    def __init__(self) -> None:
        self.got: list[dict] = []
        self.closed = asyncio.Event()

    async def accept(self) -> None:
        pass

    async def send_json(self, event: dict) -> None:
        self.got.append(event)

    async def send_text(self, raw: str) -> None:
        self.got.append(json.loads(raw))

    async def receive_text(self) -> str:
        await asyncio.Event().wait()
        raise AssertionError("never")

    async def close(self, code: int = 1000) -> None:
        self.closed.set()

    def kinds(self) -> list[str]:
        return [e["type"] for e in self.got]


class Server:
    """The live route of one server process, with a stand-in for GPT-Live and,
    unless told otherwise, everything in memory."""

    def __init__(self, port: int, log: CallLog, recorders=MemoryRecorder) -> None:
        self.settings = settings(live_endpoint=f"ws://127.0.0.1:{port}/live",
                                 live_debug_log="")
        self.log, self.recorders, self.running = log, recorders, RunningCalls()

    def call(self, who: Learner) -> tuple[Phone, asyncio.Task]:
        phone = Phone()
        memories = InMemoryMemories()
        return phone, asyncio.create_task(live_route.live(
            websocket=phone, learner=who, settings=self.settings,
            learners=InMemoryLearners(), recorders=self.recorders,
            brains=lambda **_: live_route.FallbackBrain(), memories=memories, reviews=None,
            content=ContentCache(), topics=InMemoryTopics(memories), calls=self.log,
            running=self.running))


def with_gpt_live(test) -> None:
    """Runs `test(port)` beside the stand-in for GPT-Live."""
    async def main() -> None:
        async with websockets.serve(Live([STARTED]), "127.0.0.1", 0) as server:
            async with asyncio.timeout(20):
                await test(server.sockets[0].getsockname()[1])
    asyncio.run(main())


def on_a_server(log: InMemoryCallLog, test) -> None:
    MemoryRecorder.instances.clear()
    with_gpt_live(lambda port: test(Server(port, log)))


async def until(holds) -> None:
    while not holds():
        await asyncio.sleep(0.01)


def test_the_newer_call_wins_and_the_older_one_ends_quietly():
    async def test(server: Server) -> None:
        mia = learner()
        first, older = server.call(mia)
        await until(lambda: "session.started" in first.kinds())
        second, newer = server.call(mia)
        await older  # hung up by the server, although its phone never does
        assert first.kinds()[-1] == "call.end" and first.closed.is_set()
        # Every version of the app says "Das Gespräch ist zu Ende." for this one.
        assert first.got[-1]["reason"] == "idle"
        assert "error" not in first.kinds()
        await until(lambda: "session.started" in second.kinds())
        assert [r.finished for r in MemoryRecorder.instances] == ["client", None]
        newer.cancel()
        await asyncio.gather(newer, return_exceptions=True)

    on_a_server(InMemoryCallLog(), test)


@pytest.mark.parametrize("database", [None, RuntimeError("database away")])
def test_five_calls_started_together_leave_one_running(database):
    """Also when the database can't be read: this process still knows."""
    async def test(server: Server) -> None:
        mia, tom = learner(), learner()
        other, toms = server.call(tom)
        started = [server.call(mia) for _ in range(5)]
        *older, (last, newest) = started
        await asyncio.gather(*(task for _, task in older))
        assert all(phone.kinds()[-1] == "call.end" for phone, _ in older)
        await until(lambda: "session.started" in last.kinds()
                    and "session.started" in other.kinds())
        assert not newest.done() and not toms.done()  # and Tom's goes on
        for task in (newest, toms):
            task.cancel()
        await asyncio.gather(newest, toms, return_exceptions=True)

    on_a_server(InMemoryCallLog(fail=database), test)


def test_one_learners_calls_start_one_after_another():
    """So that many at once don't take every database connection."""
    class Slow(InMemoryCallLog):
        opening: list[UUID] = []
        most = 0

        async def open(self, learner_id, *rest):
            self.opening.append(learner_id)
            self.most = max(self.most, self.opening.count(learner_id))
            self.both = getattr(self, "both", False) or len(set(self.opening)) == 2
            await asyncio.sleep(0.02)
            self.opening.remove(learner_id)
            return await super().open(learner_id, *rest)

    log = Slow()

    async def test(server: Server) -> None:
        mia, tom = learner(), learner()
        tasks = [server.call(who)[1] for who in (mia, tom, mia, tom, mia)]
        await until(lambda: len(log.calls) == 5)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    on_a_server(log, test)
    assert log.most == 1 and log.both  # and nobody waits for someone else's


def test_a_refused_call_doesnt_end_the_running_one():
    async def test(server: Server) -> None:
        mia = learner()
        first, running = server.call(mia)
        await until(lambda: "session.started" in first.kinds())
        server.log.calls[0].started_at -= timedelta(seconds=580)
        second, refused = server.call(mia)
        await refused
        assert second.kinds() == ["call.refused"] and not running.done()
        running.cancel()
        await asyncio.gather(running, return_exceptions=True)

    on_a_server(InMemoryCallLog(), test)


def test_a_hung_up_call_ends_although_its_phone_takes_nothing_any_more():
    class Dead(App):
        async def send_text(self, raw: str) -> None:
            if "call.end" in raw:
                await asyncio.Event().wait()

    async def main() -> str:
        replaced = asyncio.Event()
        async with websockets.serve(Live([STARTED]), "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            s = settings(live_endpoint=f"ws://127.0.0.1:{port}/live", live_debug_log="")
            asyncio.get_running_loop().call_later(0.2, replaced.set)
            return await asyncio.wait_for(
                relay(Dead(patience=30), s, START, replaced=replaced), 5)

    assert asyncio.run(main()) == "client"
