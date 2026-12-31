"""The learner's last talks that say how well they speak: how the review heard them
(`SPOKE_AT` in its notes, which outlives everything they delete)."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import get_sessionmaker, read_only
from app.learners.schemas import LEVEL_ALONE, Learner, level_heard
from app.level_offer.rules import IN_A_ROW, MIN_TURNS, REMEMBERED, Heard
from app.sessions.models import SessionTurnRow, TutorSessionRow


class LevelTalks(Protocol):
    async def last(self, learner: Learner, now: datetime) -> list[Heard]:
        """The last ones that count, the newest first: as many as the rules need."""


class SqlLevelTalks:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._reads = read_only(sessions)

    async def last(self, learner: Learner, now: datetime) -> list[Heard]:
        async with self._reads() as db:
            rows = (await db.execute(talks_statement(learner, now))).all()
        return [Heard(r.started_at, level) for r in rows if (level := level_heard(r.heard))]


def talks_statement(learner: Learner, now: datetime):
    """Free talks alone: in a role play the words are practised, and in writing (`text`)
    one can look them up. Held at the level they have, and since they have it; one whose
    review heard no clear level isn't there."""
    s, t = TutorSessionRow, SessionTurnRow
    turns = (select(func.count()).select_from(t)
             .where(t.session_id == s.id, t.speaker == "learner").scalar_subquery())
    heard = func.substring(s.notes_for_next_time, LEVEL_ALONE)
    since = max(now - REMEMBERED, learner.edited_at.get("level") or now - REMEMBERED)
    return (select(s.started_at, heard.label("heard"))
            .where(s.learner_id == learner.id, s.mode == "free", s.started_at >= since,
                   s.level == learner.level, s.analysis_status == "done",
                   heard.is_not(None), turns >= MIN_TURNS)
            .order_by(s.started_at.desc())
            .limit(IN_A_ROW))


class InMemoryLevelTalks:
    """For tests: what counts, by learner, the newest first."""

    def __init__(self) -> None:
        self.heard: dict[UUID, list[Heard]] = {}

    async def last(self, learner: Learner, now: datetime) -> list[Heard]:
        return self.heard.get(learner.id, [])[:IN_A_ROW]


def get_level_talks() -> LevelTalks:
    return SqlLevelTalks(get_sessionmaker())
