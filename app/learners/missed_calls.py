"""The calls agreed with the tutor that nobody took. After two of them in a row
he doesn't offer another one by himself (`History.offer_call`); the learner can
still ask for one, and once one is taken he offers again.

A call counts as taken when a conversation starts around its time. The app moves
a call that falls before the week's minutes are back to the Monday after, at the
same time of day, and only the phone knows (`TutorCalls.fit`): so a conversation
around that time counts, too."""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.learners.models import LearnerRow
from app.learners.schemas import CALL_EARLY
from app.sessions.models import TutorSessionRow

# So many in a row, and he stops offering.
ENOUGH = 2
# Taken this much later, it is still that call.
TAKEN_WITHIN = timedelta(hours=12)
# What was missed longer ago says nothing any more.
REMEMBERED = timedelta(days=60)


def past_calls_statement(learner_id: UUID, now: datetime):
    """The last agreed calls whose time is over, and the learner's clock. (A
    cancelled one isn't there: its time is taken back.)"""
    s = TutorSessionRow
    return (select(s.next_call_at, LearnerRow.timezone)
            .join(LearnerRow, LearnerRow.id == s.learner_id)
            .where(s.learner_id == learner_id,
                   s.next_call_at < now - TAKEN_WITHIN,
                   s.next_call_at > now - REMEMBERED)
            .order_by(s.started_at.desc())
            .limit(ENOUGH))


def starts_statement(learner_id: UUID, since: datetime):
    s = TutorSessionRow
    return select(s.started_at).where(s.learner_id == learner_id, s.started_at >= since,
                                      s.mode != "text")  # (writing takes no call)


def is_kept(call_at: datetime | None, start: datetime) -> bool:
    """Whether a conversation that starts now is the agreed call (`History.call_at`)."""
    return call_at is not None and call_at - CALL_EARLY <= start <= call_at + TAKEN_WITHIN


def taken(call_at: datetime, starts: Iterable[datetime], zone: ZoneInfo) -> bool:
    moments = (call_at, _moved(call_at, zone))
    return any(is_kept(at, start) for start in starts for at in moments)


def _moved(call_at: datetime, zone: ZoneInfo) -> datetime:
    """The same time of day on the Monday after, on the learner's clock."""
    there = call_at.astimezone(zone)
    monday = there.date() + timedelta(days=7 - there.weekday())
    return datetime.combine(monday, there.time(), zone).astimezone(UTC)


async def still_offers(db: AsyncSession, learner_id: UUID, now: datetime) -> bool:
    rows: Sequence = (await db.execute(past_calls_statement(learner_id, now))).all()
    if len(rows) < ENOUGH:
        return True
    calls = [r.next_call_at for r in rows]
    starts = (await db.scalars(starts_statement(learner_id, min(calls) - CALL_EARLY))).all()
    try:
        zone = ZoneInfo(rows[0].timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    return any(taken(at, starts, zone) for at in calls)
