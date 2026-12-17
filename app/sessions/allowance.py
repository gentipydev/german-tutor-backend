"""A learner's live minutes (the course, phase 3, 2026-12-17).

The live model costs money by the second, so the calls of the levels in
CALL_LIMIT_LEVELS have limits: a daily allowance per learner, counted over
every call of their day (in their timezone, UTC without one), a length per
call (a unit's Sprechzeit by level, a free conversation's longest), and the
idle guard (app/live/guard.py). A call's limit is the smaller of its own and
what is left of the day; with less than MIN_CALL_SECONDS left, none starts.

What a call used is GPT-Live's own count (`billed_seconds`, written while it
runs). A call without one counts by the wall clock: from its start to its
end, or, while it has no end, to now (a call running now, before its first
count). One without an end that started longer ago than any call can last
was cut off (the server stopped): it counts what was billed, or a minute."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from typing import Annotated, Literal, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy import Float, and_, case, cast, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker, read_only
from app.learners.schemas import Learner
from app.sessions.models import TutorSessionRow

Mode = Literal["free", "mission"]
EndsBy = Literal["limit", "allowance"]

# A call without an end or a count of its own, started longer ago than this
# beyond the longest call, was cut off: it counts this much.
CUT_OFF_SECONDS = 60.0
_GRACE = timedelta(minutes=2)


class Allowance(BaseModel):
    """What the app needs to know before the learner taps: whether their
    calls are limited, how much of today is left, and how long the two
    kinds of call last at their level."""

    limited: bool
    daily_seconds: int
    used_seconds: int
    left_seconds: int
    # No call starts with less than this left of the day.
    min_call_seconds: int
    # A unit's Sprechzeit at their level, and a free conversation's longest.
    mission_seconds: int
    free_seconds: int
    # When the day's minutes start again (midnight in their timezone).
    resets_at: datetime

    @property
    def can_start(self) -> bool:
        return not self.limited or self.left_seconds >= self.min_call_seconds


@dataclass(frozen=True)
class CallPlan:
    """One call's limits. `limit_seconds` None: no limit (a level outside
    CALL_LIMIT_LEVELS, as before the course). `ends_by` says which limit it
    is: the call's own ("limit") or the day's ("allowance")."""

    mode: Mode
    limit_seconds: int | None = None
    ends_by: EndsBy | None = None
    idle_ask: float | None = None
    idle_end: float | None = None
    closing: float = 0.0

    @property
    def limited(self) -> bool:
        return self.limit_seconds is not None


def limited(settings: Settings, learner: Learner) -> bool:
    return learner.level in settings.call_limit_levels


def zone_of(learner: Learner) -> ZoneInfo:
    try:
        return ZoneInfo(learner.timezone) if learner.timezone else ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def day_of(learner: Learner, now: datetime) -> tuple[datetime, datetime]:
    """The start of the learner's day and of the next, in UTC."""
    zone = zone_of(learner)
    local = now.astimezone(zone)
    start = datetime.combine(local.date(), time(), zone)
    following = datetime.combine(local.date() + timedelta(days=1), time(), zone)
    return start.astimezone(UTC), following.astimezone(UTC)


def allowance_of(settings: Settings, learner: Learner, used: float,
                 now: datetime) -> Allowance:
    _, resets = day_of(learner, now)
    used_s = max(0, round(used))
    return Allowance(
        limited=limited(settings, learner),
        daily_seconds=settings.daily_live_seconds,
        used_seconds=used_s,
        left_seconds=max(0, settings.daily_live_seconds - used_s),
        min_call_seconds=settings.min_call_seconds,
        mission_seconds=settings.mission_seconds_for(learner.level),
        free_seconds=settings.free_call_seconds,
        resets_at=resets,
    )


def plan_call(settings: Settings, learner: Learner, mode: Mode,
              allowance: Allowance) -> CallPlan | None:
    """This call's limits, or None when it may not start (the day's minutes
    are used up)."""
    if not allowance.limited:
        return CallPlan(mode=mode)
    if not allowance.can_start:
        return None
    own = allowance.mission_seconds if mode == "mission" else allowance.free_seconds
    left = allowance.left_seconds
    return CallPlan(
        mode=mode,
        limit_seconds=min(own, left),
        ends_by="allowance" if left < own else "limit",
        idle_ask=settings.idle_ask_seconds,
        idle_end=settings.idle_end_seconds,
        closing=settings.call_closing_seconds,
    )


# ---- What a learner's calls used (tests/test_calls.py) -------------------------

def used_statement(learner_id: UUID, since: datetime, now: datetime,
                   longest: float):
    """The seconds the learner's calls since `since` used, as one number."""
    t = TutorSessionRow
    wall_to_now = func.extract("epoch", literal(now) - t.started_at)
    running = and_(t.ended_at.is_(None),
                   t.started_at > literal(now) - timedelta(seconds=longest) - _GRACE)
    seconds = case(
        (running, func.greatest(func.coalesce(cast(t.billed_seconds, Float), 0.0),
                                wall_to_now)),
        (t.billed_seconds.is_not(None), cast(t.billed_seconds, Float)),
        (t.ended_at.is_not(None), func.extract("epoch", t.ended_at - t.started_at)),
        else_=CUT_OFF_SECONDS,
    )
    return (select(func.coalesce(func.sum(seconds), 0.0))
            .where(t.learner_id == learner_id, t.started_at >= since))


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


def call_statement(learner_id: UUID, session_id: UUID):
    """One call, only if it is the learner's."""
    t = TutorSessionRow
    return (select(t.id, t.topic_id, t.mode, t.started_at, t.ended_at, t.end_reason,
                   t.limit_seconds, t.mission_result.label("mission"), t.recap_de,
                   t.recap_en)
            .where(t.id == session_id, t.learner_id == learner_id))


class CallLog(Protocol):
    async def used_seconds(self, learner_id: UUID, since: datetime,
                           now: datetime) -> float:
        """The live seconds the learner's calls since `since` used."""

    async def call(self, learner_id: UUID, session_id: UUID) -> CallRecord | None:
        """One of the learner's calls; None if there is none of theirs."""


class SqlCallLog:
    def __init__(self, sessions: async_sessionmaker[AsyncSession],
                 longest: float) -> None:
        self._sessions = sessions
        self._longest = longest

    async def used_seconds(self, learner_id: UUID, since: datetime,
                           now: datetime) -> float:
        async with self._sessions() as db:
            used = await db.scalar(used_statement(learner_id, since, now, self._longest))
        return float(used or 0.0)

    async def call(self, learner_id: UUID, session_id: UUID) -> CallRecord | None:
        async with self._sessions() as db:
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
    """The same counting rules over a list (tests, and the server without a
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

    async def used_seconds(self, learner_id: UUID, since: datetime,
                           now: datetime) -> float:
        if self.fail is not None:
            raise self.fail
        total = 0.0
        for c in self.calls:
            if c.learner_id != learner_id or c.started_at < since:
                continue
            wall = (now - c.started_at).total_seconds()
            if c.ended_at is None and c.started_at > now - timedelta(
                    seconds=self.longest) - _GRACE:
                total += max(c.billed_seconds or 0.0, wall)
            elif c.billed_seconds is not None:
                total += c.billed_seconds
            elif c.ended_at is not None:
                total += (c.ended_at - c.started_at).total_seconds()
            else:
                total += CUT_OFF_SECONDS
        return total


async def allowance_for(settings: Settings, log: CallLog, learner: Learner,
                        now: Callable[[], datetime] = lambda: datetime.now(UTC),
                        ) -> Allowance:
    """The learner's allowance now. A level without limits never reads the
    log."""
    at = now()
    if not limited(settings, learner):
        return allowance_of(settings, learner, 0, at)
    since, _ = day_of(learner, at)
    return allowance_of(settings, learner,
                        await log.used_seconds(learner.id, since, at), at)


def longest_call(settings: Settings) -> float:
    return float(max(settings.free_call_seconds, settings.mission_seconds_other,
                     *settings.mission_seconds.values()))


def get_call_log(settings: Annotated[Settings, Depends(get_settings)]) -> CallLog:
    return SqlCallLog(read_only(get_sessionmaker()), longest_call(settings))
