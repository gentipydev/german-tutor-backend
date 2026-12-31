"""A learner's live minutes (the course, phase 3; a week's since 2026-12-22).

The live model costs money by the second, so the calls of the levels in
CALL_LIMIT_LEVELS have limits: an allowance per learner, counted over every
call of their week (from Monday 00:00 in their timezone, UTC without one), a
length per call (a unit's Sprechzeit by level, a free conversation's longest),
and the idle guard (app/live/guard.py). A call's limit is the smaller of its
own and what is left of the week; with less than MIN_CALL_SECONDS left, none
starts. How much a week has is the learner's plan (`live_plan_of`).

A learner has one running call: `CallLog.open` counts, decides, ends the call
before and writes the new one in one step per learner, so calls started
together share one allowance.

What a call used is its time by the clock, never what OpenAI counts beyond it
(app/sessions/length.py): from its start to its end, or, while it runs, to now.
One without an end that started longer ago than any call can last was cut off
(the server stopped): it counts what was billed, or a minute."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends
from pydantic import BaseModel, field_validator
from sqlalchemy import and_, case, func, insert, literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker, read_only
from app.learners.models import LearnerRow
from app.learners.schemas import CefrLevel, Learner
from app.sessions.length import lasted, seconds_of
from app.sessions.models import TutorSessionRow

log = logging.getLogger(__name__)

# ("text" and "exam" too: the check on `tutor_sessions.mode` knows all four.)
Mode = Literal["free", "mission", "text", "exam"]
EndsBy = Literal["limit", "allowance"]
Period = Literal["week"]

# Up to here an easier question comes before "Bist du noch da?" (app/live/guard.py).
_HELPED_UP_TO = (CefrLevel.A0, CefrLevel.A1, CefrLevel.A2)

# A call without an end or a count of its own, started longer ago than this
# beyond the longest call, was cut off: it counts this much.
CUT_OFF_SECONDS = 60.0
_GRACE = timedelta(minutes=2)

# An app from before the week reminds the learner at `resets_at` at the
# earliest, which would be midnight: it is told this hour of the Monday.
_OLDER_APPS_RESET = time(8)


class Allowance(BaseModel):
    """What the app needs to know before the learner taps: whether their
    calls are limited, how much of the week is left, and how long the two
    kinds of call last at their level."""

    limited: bool
    # What their plan gives them ("free"), and per what.
    plan: str
    period: Period
    period_seconds: int
    left_seconds: int
    # This week's Monday and the next one's, 00:00 in their timezone.
    period_starts_at: datetime
    renews_at: datetime
    # Their date today, and the live seconds of that day (the daily goal).
    today: date
    today_seconds: int
    # No call starts with less than this left of the week.
    min_call_seconds: int
    # A unit's Sprechzeit at their level, and a free conversation's longest.
    mission_seconds: int
    free_seconds: int
    # For apps from before the week, which need all three: the plan's seconds,
    # today's use (they add it to the daily goal and the days in a row) and
    # when the minutes are back (_OLDER_APPS_RESET).
    daily_seconds: int
    used_seconds: int
    resets_at: datetime

    @property
    def can_start(self) -> bool:
        return not self.limited or self.left_seconds >= self.min_call_seconds


@dataclass(frozen=True)
class CallPlan:
    """One call's limits. `limit_seconds` None: no limit (a level outside
    CALL_LIMIT_LEVELS, as before the course). `ends_by` says which limit it
    is: the call's own ("limit") or the week's ("allowance")."""

    mode: Mode
    limit_seconds: int | None = None
    ends_by: EndsBy | None = None
    idle_help: float | None = None  # for beginners, before they are asked
    idle_ask: float | None = None
    idle_end: float | None = None
    closing: float = 0.0

    @property
    def limited(self) -> bool:
        return self.limit_seconds is not None


@dataclass(frozen=True)
class LivePlan:
    """What a learner's plan gives them: `seconds` of live time per `period`."""

    name: str
    seconds: int
    period: Period = "week"


@dataclass(frozen=True)
class Week:
    """A learner's week and day around a moment: times in UTC, `today` as
    their calendar says it."""

    starts: datetime
    renews: datetime
    day_starts: datetime
    today: date
    zone: ZoneInfo


@dataclass(frozen=True)
class Used:
    """The live seconds of the learner's calls this week, and of those today."""

    period: float = 0.0
    today: float = 0.0


@dataclass(frozen=True)
class OpenedCall:
    """A call the learner asked for: its limits, or None when it may not
    start. `session_id` is its row; None: it runs unrecorded."""

    allowance: Allowance
    plan: CallPlan | None
    session_id: UUID | None = None


def live_plan_of(settings: Settings, learner: Learner) -> LivePlan:
    """The one place that knows what a learner has. Everyone has the free
    plan today; a paid one is decided here."""
    return LivePlan("free", settings.free_weekly_live_seconds)


def limited(settings: Settings, learner: Learner) -> bool:
    return learner.level in settings.call_limit_levels


def zone_of(learner: Learner) -> ZoneInfo:
    try:
        return ZoneInfo(learner.timezone) if learner.timezone else ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def week_of(learner: Learner, now: datetime) -> Week:
    """The learner's week, from Monday 00:00 on their clock to the next, also
    when the clocks change in it."""
    zone = zone_of(learner)
    today = now.astimezone(zone).date()
    monday = today - timedelta(days=today.weekday())

    def midnight(day: date) -> datetime:
        return datetime.combine(day, time(), zone).astimezone(UTC)

    return Week(starts=midnight(monday), renews=midnight(monday + timedelta(days=7)),
                day_starts=midnight(today), today=today, zone=zone)


def allowance_of(settings: Settings, learner: Learner, used: Used,
                 now: datetime) -> Allowance:
    plan, week = live_plan_of(settings, learner), week_of(learner, now)
    today = max(0, round(used.today))
    back = datetime.combine(week.renews.astimezone(week.zone).date(), _OLDER_APPS_RESET,
                            week.zone)
    return Allowance(
        limited=limited(settings, learner),
        plan=plan.name,
        period=plan.period,
        period_seconds=plan.seconds,
        left_seconds=max(0, plan.seconds - max(0, round(used.period))),
        period_starts_at=week.starts,
        renews_at=week.renews,
        today=week.today,
        today_seconds=today,
        min_call_seconds=settings.min_call_seconds,
        mission_seconds=settings.mission_seconds_for(learner.level),
        free_seconds=settings.free_call_seconds,
        daily_seconds=plan.seconds,
        used_seconds=today,
        resets_at=back.astimezone(UTC),
    )


def plan_call(settings: Settings, learner: Learner, mode: Mode,
              allowance: Allowance, seconds: int | None = None) -> CallPlan | None:
    """This call's limits, or None when it may not start (the week's minutes
    are used up). `seconds`: its own length, when its mode doesn't say it."""
    if not allowance.limited:
        return CallPlan(mode=mode)
    if not allowance.can_start:
        return None
    own = seconds or (allowance.mission_seconds if mode == "mission"
                      else allowance.free_seconds)
    left = allowance.left_seconds
    return CallPlan(
        mode=mode,
        limit_seconds=min(own, left),
        ends_by="allowance" if left < own else "limit",
        idle_help=(settings.idle_help_seconds or None
                   if learner.level in _HELPED_UP_TO and mode != "exam" else None),
        idle_ask=settings.idle_ask_seconds,
        idle_end=settings.idle_end_seconds,
        closing=settings.call_closing_seconds,
    )


# ---- What a learner's calls used (tests/test_calls.py) -------------------------

def _call():
    """Not a conversation in writing (app/chat/): that stays open for hours, uses
    no live minutes, and no call takes its place."""
    return TutorSessionRow.mode != "text"


def _running(now: datetime, longest: float):
    """A call without an end that started no longer ago than a call can last."""
    t = TutorSessionRow
    return and_(t.ended_at.is_(None), _call(),
                t.started_at > literal(now) - timedelta(seconds=longest) - _GRACE)


def used_statement(learner_id: UUID, week: Week, now: datetime, longest: float):
    """The seconds the learner's calls of that week used, and those of today."""
    t = TutorSessionRow
    seconds = case(
        (_running(now, longest), func.extract("epoch", literal(now) - t.started_at)),
        else_=func.coalesce(seconds_of(), CUT_OFF_SECONDS),
    )
    today = func.sum(seconds).filter(t.started_at >= week.day_starts)
    return (select(func.coalesce(func.sum(seconds), 0.0).label("period"),
                   func.coalesce(today, 0.0).label("today"))
            .where(t.learner_id == learner_id, t.started_at >= week.starts, _call()))


class CallRecord(BaseModel):
    """One of the learner's calls as the app's recap card reads it: what it
    was, how it ended (null: still running), and for a mission what the
    learner managed; the review's recap once it has written it."""

    id: UUID
    topic_id: str | None
    mode: Mode
    started_at: datetime
    ended_at: datetime | None
    end_reason: str | None
    limit_seconds: int | None
    mission: dict | None
    recap_de: str | None
    recap_en: str | None

    @field_validator("mission")
    @classmethod
    def _only_a_whole_result(cls, v: dict | None) -> dict | None:
        """While a play runs, and after a server that stopped in the middle of one, its row
        has only what it began with (`session_row`): an app has nothing to show for that."""
        return None if v and v.get("begun") else v


def call_statement(learner_id: UUID, session_id: UUID):
    """One call, only if it is the learner's."""
    t = TutorSessionRow
    return (select(t.id, t.topic_id, t.mode, t.started_at, t.ended_at, t.end_reason,
                   t.limit_seconds, t.mission_result.label("mission"), t.recap_de,
                   t.recap_en)
            .where(t.id == session_id, t.learner_id == learner_id, _call()))


# What a call that asks to start gets, once what the week has used is known.
Decide = Callable[[Used], OpenedCall]


class CallLog(Protocol):
    async def used(self, learner_id: UUID, week: Week, now: datetime) -> Used:
        """The live seconds of the learner's calls that week and today."""

    async def open(self, learner_id: UUID, week: Week, now: datetime, decide: Decide,
                   row: dict) -> OpenedCall:
        """Counts, decides and, if the call may start, ends the learner's
        running one and writes `row` for the new one: one step, for one of the
        learner's calls after the other."""

    async def call(self, learner_id: UUID, session_id: UUID) -> CallRecord | None:
        """One of the learner's calls; None if there is none of theirs."""


class SqlCallLog:
    """`sessions` with transactions; what only reads does without."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession],
                 longest: float) -> None:
        self._sessions = sessions
        self._reads = read_only(sessions)
        self._longest = longest

    async def _count(self, db: AsyncSession, learner_id: UUID, week: Week,
                     now: datetime) -> Used:
        found = (await db.execute(used_statement(learner_id, week, now, self._longest))).one()
        return Used(period=float(found.period), today=float(found.today))

    async def used(self, learner_id: UUID, week: Week, now: datetime) -> Used:
        async with self._reads() as db:
            return await self._count(db, learner_id, week, now)

    async def open(self, learner_id: UUID, week: Week, now: datetime, decide: Decide,
                   row: dict) -> OpenedCall:
        t = TutorSessionRow
        opened: OpenedCall | None = None
        try:
            async with self._sessions() as db, db.begin():
                # The learner's own row is the lock (FOR NO KEY UPDATE: what
                # refers to it can still be written). The statements after it
                # see what the call before wrote.
                await db.execute(select(LearnerRow.id).where(LearnerRow.id == learner_id)
                                 .with_for_update(key_share=True))
                opened = decide(await self._count(db, learner_id, week, now))
                if opened.plan is None:
                    return opened
                await db.execute(
                    update(t).where(t.learner_id == learner_id, _running(now, self._longest))
                    .values(ended_at=func.clock_timestamp(), end_reason="client"))
                made = await db.scalar(
                    insert(t).values(**row, learner_id=learner_id,
                                     limit_seconds=opened.plan.limit_seconds)
                    .returning(t.id))
        except Exception:
            if opened is None:
                raise
            log.exception("could not record the call; it starts unrecorded")
            return opened
        return replace(opened, session_id=made)

    async def call(self, learner_id: UUID, session_id: UUID) -> CallRecord | None:
        async with self._reads() as db:
            row = (await db.execute(call_statement(learner_id, session_id))).first()
        return None if row is None else CallRecord.model_validate(row._asdict())


@dataclass
class LoggedCall:
    """A call as the in-memory log keeps it (tests)."""

    learner_id: UUID
    started_at: datetime
    ended_at: datetime | None = None
    billed_seconds: float | None = None


@dataclass
class InMemoryCallLog:
    """The same rules over a list (tests, and the server without a
    database)."""

    calls: list[LoggedCall] = field(default_factory=list)
    records: dict[UUID, tuple[UUID, CallRecord]] = field(default_factory=dict)
    longest: float = 900.0
    fail: Exception | None = None

    async def call(self, learner_id: UUID, session_id: UUID) -> CallRecord | None:
        if self.fail is not None:
            raise self.fail
        found = self.records.get(session_id)
        return found[1] if found and found[0] == learner_id else None

    def _running(self, c: LoggedCall, now: datetime) -> bool:
        return c.ended_at is None and c.started_at > now - timedelta(
            seconds=self.longest) - _GRACE

    def _seconds(self, c: LoggedCall, now: datetime) -> float:
        if self._running(c, now):
            return (now - c.started_at).total_seconds()
        seconds = lasted(c.started_at, c.ended_at, c.billed_seconds)
        return CUT_OFF_SECONDS if seconds is None else seconds

    async def used(self, learner_id: UUID, week: Week, now: datetime) -> Used:
        if self.fail is not None:
            raise self.fail
        theirs = [c for c in self.calls
                  if c.learner_id == learner_id and c.started_at >= week.starts]
        return Used(
            period=sum(self._seconds(c, now) for c in theirs),
            today=sum(self._seconds(c, now) for c in theirs
                      if c.started_at >= week.day_starts))

    async def open(self, learner_id: UUID, week: Week, now: datetime, decide: Decide,
                   row: dict) -> OpenedCall:
        opened = decide(await self.used(learner_id, week, now))
        if opened.plan is None:
            return opened
        for c in self.calls:
            if c.learner_id == learner_id and self._running(c, now):
                c.ended_at = now
        self.calls.append(LoggedCall(learner_id, now))
        return replace(opened, session_id=row.get("id") or uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


async def allowance_for(settings: Settings, log: CallLog, learner: Learner,
                        now: Callable[[], datetime] = _now) -> Allowance:
    """The learner's allowance now. A level without limits never reads the
    log."""
    at = now()
    used = (await log.used(learner.id, week_of(learner, at), at)
            if limited(settings, learner) else Used())
    return allowance_of(settings, learner, used, at)


def decide_call(settings: Settings, learner: Learner, mode: Mode, used: Used,
                now: datetime, seconds: int | None = None) -> OpenedCall:
    allowance = allowance_of(settings, learner, used, now)
    return OpenedCall(allowance, plan_call(settings, learner, mode, allowance, seconds))


async def open_call(settings: Settings, log: CallLog, learner: Learner, mode: Mode,
                    row: dict, now: Callable[[], datetime] = _now,
                    seconds: int | None = None) -> OpenedCall:
    """Starts a call of the learner's, if their week still has one; `row` is
    what `tutor_sessions` keeps of it (app/sessions/recorder.py)."""
    at = now()
    return await log.open(learner.id, week_of(learner, at), at,
                          lambda used: decide_call(settings, learner, mode, used, at,
                                                   seconds), row)


def longest_call(settings: Settings) -> float:
    return float(max(settings.free_call_seconds, settings.mission_seconds_other,
                     *settings.mission_seconds.values()))


def get_call_log(settings: Annotated[Settings, Depends(get_settings)]) -> CallLog:
    return SqlCallLog(get_sessionmaker(), longest_call(settings))
