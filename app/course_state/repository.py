"""The learner's course state: cards (latest edit wins) and days (the
greatest count wins), with the SQL the routes use and an in-memory twin for
tests. Every statement names the learner (tests/test_course_state.py)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.brain.models import LearnerWordRow
from app.core.db import get_sessionmaker, read_only
from app.course_state.models import ActivityDayRow, CourseCardRow
from app.course_state.schemas import Card, CardIn, Day, DayIn, ReviewWord
from app.grammar.practice import CARD as RULE_CARD
from app.grammar.practice import RulePractice, rules_of

WORDS = 200  # the notebook's words to review, newest first
DAYS = 400  # days of practice sent back


class CourseStateRepository(Protocol):
    async def cards(self, learner_id: UUID) -> list[Card]: ...
    async def store_cards(self, learner_id: UUID, cards: list[CardIn]) -> int: ...
    async def days(self, learner_id: UUID, since: date) -> list[Day]: ...
    async def store_days(self, learner_id: UUID, days: list[DayIn]) -> int: ...
    async def words(self, learner_id: UUID) -> list[ReviewWord]: ...
    async def rules(self, learner_id: UUID) -> dict[str, RulePractice]:
        """What they have practised of each grammar rule."""


# ---- Statements -------------------------------------------------------------------

def cards_statement(learner_id: UUID):
    c = CourseCardRow
    return select(c.key, c.state, c.edited_at).where(c.learner_id == learner_id) \
        .order_by(c.key)


def rule_cards_statement(learner_id: UUID):
    c = CourseCardRow
    return select(c.key, c.state) \
        .where(c.learner_id == learner_id, c.key.startswith(RULE_CARD, autoescape=True))


def store_cards_statement(learner_id: UUID, cards: list[CardIn]):
    """Upserts the cards; one already kept changes only if this edit is
    later (the latest edit wins). Returns the keys that changed."""
    c = CourseCardRow
    stmt = pg_insert(c).values([
        {"learner_id": learner_id, "key": card.key, "state": card.state,
         "edited_at": card.edited_at} for card in cards])
    return stmt.on_conflict_do_update(
        index_elements=[c.learner_id, c.key],
        set_={"state": stmt.excluded.state, "edited_at": stmt.excluded.edited_at,
              "updated_at": func.now()},
        where=c.edited_at < stmt.excluded.edited_at,
    ).returning(c.key)


def days_statement(learner_id: UUID, since: date):
    d = ActivityDayRow
    return select(d.day, d.seconds, d.live_seconds) \
        .where(d.learner_id == learner_id, d.day >= since).order_by(d.day)


def store_days_statement(learner_id: UUID, days: list[DayIn]):
    """Upserts the days; each count keeps the greater of what was kept and
    what came (a day's count only grows, and a resend changes nothing)."""
    d = ActivityDayRow
    stmt = pg_insert(d).values([
        {"learner_id": learner_id, "day": day.day, "seconds": day.seconds,
         "live_seconds": day.live_seconds} for day in days])
    return stmt.on_conflict_do_update(
        index_elements=[d.learner_id, d.day],
        set_={"seconds": func.greatest(d.seconds, stmt.excluded.seconds),
              "live_seconds": func.greatest(d.live_seconds, stmt.excluded.live_seconds),
              "updated_at": func.now()},
    ).returning(d.day)


def review_words_statement(learner_id: UUID, limit: int = WORDS):
    w = LearnerWordRow
    return select(w.id, w.lemma, w.pos, w.article, w.gloss, w.source) \
        .where(w.learner_id == learner_id, w.source.in_(("taught", "asked"))) \
        .order_by(w.last_seen_at.desc(), w.id.desc()).limit(limit)


def _dedupe(items: Iterable, key) -> list:
    """The last of each key (a request naming one twice)."""
    return list({key(i): i for i in items}.values())


class SqlCourseState:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._reads = read_only(sessions)

    async def cards(self, learner_id: UUID) -> list[Card]:
        async with self._reads() as db:
            rows = (await db.execute(cards_statement(learner_id))).all()
        return [Card(key=r.key, state=r.state, edited_at=r.edited_at) for r in rows]

    async def store_cards(self, learner_id: UUID, cards: list[CardIn]) -> int:
        cards = _dedupe(sorted(cards, key=lambda c: c.edited_at), lambda c: c.key)
        async with self._sessions() as db, db.begin():
            rows = (await db.execute(store_cards_statement(learner_id, cards))).all()
        return len(rows)

    async def days(self, learner_id: UUID, since: date) -> list[Day]:
        async with self._reads() as db:
            rows = (await db.execute(days_statement(learner_id, since))).all()
        return [Day(day=r.day, seconds=r.seconds, live_seconds=r.live_seconds)
                for r in rows]

    async def store_days(self, learner_id: UUID, days: list[DayIn]) -> int:
        days = list({d.day: DayIn(day=d.day,
                                  seconds=max(x.seconds for x in days if x.day == d.day),
                                  live_seconds=max(x.live_seconds for x in days
                                                   if x.day == d.day))
                     for d in days}.values())
        async with self._sessions() as db, db.begin():
            rows = (await db.execute(store_days_statement(learner_id, days))).all()
        return len(rows)

    async def words(self, learner_id: UUID) -> list[ReviewWord]:
        async with self._reads() as db:
            rows = (await db.execute(review_words_statement(learner_id))).all()
        return [ReviewWord(id=r.id, lemma=r.lemma, pos=r.pos, article=r.article,
                           gloss=r.gloss, source=r.source) for r in rows]

    async def rules(self, learner_id: UUID) -> dict[str, RulePractice]:
        async with self._reads() as db:
            rows = (await db.execute(rule_cards_statement(learner_id))).all()
        return rules_of((r.key, r.state) for r in rows)


@dataclass
class InMemoryCourseState:
    """The same rules over dicts (tests)."""

    kept_cards: dict[tuple[UUID, str], Card] = field(default_factory=dict)
    kept_days: dict[tuple[UUID, date], Day] = field(default_factory=dict)
    review_words: dict[UUID, list[ReviewWord]] = field(default_factory=dict)

    async def cards(self, learner_id: UUID) -> list[Card]:
        return sorted((c for (lid, _), c in self.kept_cards.items() if lid == learner_id),
                      key=lambda c: c.key)

    async def store_cards(self, learner_id: UUID, cards: list[CardIn]) -> int:
        stored = set()
        for card in sorted(cards, key=lambda c: c.edited_at):
            kept = self.kept_cards.get((learner_id, card.key))
            if kept is None or kept.edited_at < card.edited_at:
                self.kept_cards[(learner_id, card.key)] = Card(
                    key=card.key, state=card.state, edited_at=card.edited_at)
                stored.add(card.key)
        return len(stored)

    async def days(self, learner_id: UUID, since: date) -> list[Day]:
        return sorted((d for (lid, day), d in self.kept_days.items()
                       if lid == learner_id and day >= since), key=lambda d: d.day)

    async def store_days(self, learner_id: UUID, days: list[DayIn]) -> int:
        seen = set()
        for d in days:
            kept = self.kept_days.get((learner_id, d.day))
            self.kept_days[(learner_id, d.day)] = Day(
                day=d.day, seconds=max(d.seconds, kept.seconds if kept else 0),
                live_seconds=max(d.live_seconds, kept.live_seconds if kept else 0))
            seen.add(d.day)
        return len(seen)

    async def words(self, learner_id: UUID) -> list[ReviewWord]:
        return self.review_words.get(learner_id, [])[:WORDS]

    async def rules(self, learner_id: UUID) -> dict[str, RulePractice]:
        return rules_of((c.key, c.state) for c in await self.cards(learner_id))


def since_for(today: date) -> date:
    return today - timedelta(days=DAYS)


def get_course_state() -> CourseStateRepository:
    return SqlCourseState(get_sessionmaker())


def now_utc() -> datetime:
    from datetime import UTC
    return datetime.now(UTC)
