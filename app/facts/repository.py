"""The facts in the database and (for tests) in memory. Every statement names
the learner: nobody reads or deletes another's. One that has expired is never
read again, and a job deletes it (`forget_expired_forever`)."""

import asyncio
import logging
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import get_sessionmaker, read_only
from app.facts.forget import delete_for_good
from app.facts.models import Fact, LearnerFactRow
from app.learners.models import LearnerRow
from app.learners.schemas import DELETED, deleted_since

log = logging.getLogger(__name__)

EVERY = 6 * 3600.0
# What he remembers of one learner at most, beside their appointments.
MOST_KEPT = 30
FIRST_AFTER = 120.0


class FactRepository(Protocol):
    async def of(self, learner_id: UUID, now: datetime) -> list[Fact]:
        """What is known of them, the newest first."""

    async def delete(self, learner_id: UUID, fact_id: UUID) -> bool:
        """Whether there was one of theirs. Its appointment goes with it, and whatever
        could still name it to him (app/facts/forget.py)."""

    async def asked(self, learner_id: UUID, fact_id: UUID, now: datetime) -> None:
        """The tutor has asked about it; the first time counts."""

    async def learn(self, learner_id: UUID, new: Sequence[Fact],
                    replaced: Collection[UUID] = (), since: datetime | None = None) -> None:
        """Keeps `new`, in place of `replaced`, and of the oldest when it gets
        too much. Never touches an appointment. `since`: when the conversation began
        that it comes from; nothing is kept if they have deleted something since."""

    async def forget_expired(self, now: datetime) -> int: ...


def fact_of(row: LearnerFactRow) -> Fact:
    return Fact(row.id, row.kind, row.text_de, row.expires_at, row.happens_at, row.day_only,
                row.asked_at, row.created_at)


def facts_statement(learner_id: UUID, now: datetime):
    f = LearnerFactRow
    return (select(f).where(f.learner_id == learner_id, f.expires_at > now)
            .order_by(f.created_at.desc(), f.id))


def delete_statement(learner_id: UUID, fact_id: UUID):
    f = LearnerFactRow
    return delete(f).where(f.id == fact_id, f.learner_id == learner_id).returning(f.id)


def asked_statement(learner_id: UUID, fact_id: UUID, now: datetime):
    f = LearnerFactRow
    return (update(f).where(f.id == fact_id, f.learner_id == learner_id)
            .values(asked_at=func.coalesce(f.asked_at, now)))


def replaced_statement(learner_id: UUID, ids: Collection[UUID]):
    f = LearnerFactRow
    return delete(f).where(f.learner_id == learner_id, f.id.in_(ids), f.kind != "appointment")


def too_many_statement(learner_id: UUID):
    """All but the newest `MOST_KEPT`."""
    f = LearnerFactRow
    old = (select(f.id).where(f.learner_id == learner_id, f.kind != "appointment")
           .order_by(f.created_at.desc(), f.id).offset(MOST_KEPT))
    return (delete(f).where(f.learner_id == learner_id, f.id.in_(old))
            .execution_options(synchronize_session=False))


def expired_statement(now: datetime):
    f = LearnerFactRow
    return delete(f).where(f.expires_at <= now).returning(f.id)


class SqlFacts:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._reads = read_only(sessions)

    async def of(self, learner_id: UUID, now: datetime) -> list[Fact]:
        async with self._reads() as db:
            return [fact_of(r) for r in
                    (await db.scalars(facts_statement(learner_id, now))).all()]

    async def delete(self, learner_id: UUID, fact_id: UUID) -> bool:
        async with self._sessions() as db, db.begin():
            return await delete_for_good(db, learner_id, delete_statement(learner_id, fact_id))

    async def asked(self, learner_id: UUID, fact_id: UUID, now: datetime) -> None:
        async with self._sessions() as db, db.begin():
            await db.execute(asked_statement(learner_id, fact_id, now))

    async def learn(self, learner_id: UUID, new: Sequence[Fact],
                    replaced: Collection[UUID] = (), since: datetime | None = None) -> None:
        async with self._sessions() as db, db.begin():
            # One of the learner's writes after the other. (Their account may be
            # gone by now: then there is nobody to remember anything of.)
            edited_at = await db.scalar(
                select(LearnerRow.edited_at).where(LearnerRow.id == learner_id)
                .with_for_update(key_share=True))
            if edited_at is None or deleted_since(edited_at, since):
                return
            if replaced:
                await db.execute(replaced_statement(learner_id, replaced))
            db.add_all(LearnerFactRow(
                id=f.id, learner_id=learner_id, kind=f.kind, text_de=f.text_de,
                happens_at=f.happens_at, day_only=f.day_only, expires_at=f.expires_at,
                asked_at=f.asked_at, created_at=f.created_at) for f in new)
            await db.flush()
            await db.execute(too_many_statement(learner_id))

    async def forget_expired(self, now: datetime) -> int:
        async with self._sessions() as db, db.begin():
            return len((await db.scalars(expired_statement(now))).all())


class InMemoryFacts:
    """The same, for tests."""

    def __init__(self) -> None:
        self.rows: dict[UUID, tuple[UUID, Fact]] = {}
        self.edited: dict[UUID, dict[str, datetime]] = {}  # when they deleted one

    def add(self, learner_id: UUID, *facts: Fact) -> None:
        for fact in facts:
            self.rows[fact.id] = (learner_id, fact)

    async def of(self, learner_id: UUID, now: datetime) -> list[Fact]:
        mine = [f for who, f in self.rows.values() if who == learner_id and f.expires_at > now]
        return sorted(mine, key=lambda f: f.created_at or now, reverse=True)

    async def delete(self, learner_id: UUID, fact_id: UUID) -> bool:
        if self.rows.get(fact_id, (None,))[0] != learner_id:
            return False
        del self.rows[fact_id]
        self.edited[learner_id] = {DELETED: datetime.now(UTC)}
        return True

    async def asked(self, learner_id: UUID, fact_id: UUID, now: datetime) -> None:
        who, fact = self.rows.get(fact_id, (None, None))
        if fact is not None and who == learner_id:
            self.rows[fact_id] = (who, replace(fact, asked_at=fact.asked_at or now))

    async def learn(self, learner_id: UUID, new: Sequence[Fact],
                    replaced: Collection[UUID] = (), since: datetime | None = None) -> None:
        if deleted_since(self.edited.get(learner_id, {}), since):
            return

        def told() -> list[Fact]:
            mine = [f for who, f in self.rows.values()
                    if who == learner_id and f.kind != "appointment"]
            return sorted(mine, key=lambda f: f.created_at, reverse=True)

        for f in told():
            if f.id in replaced:
                del self.rows[f.id]
        self.add(learner_id, *new)
        for f in told()[MOST_KEPT:]:
            del self.rows[f.id]

    async def forget_expired(self, now: datetime) -> int:
        gone = [i for i, (_, f) in self.rows.items() if f.expires_at <= now]
        for i in gone:
            del self.rows[i]
        return len(gone)


def get_facts() -> FactRepository:
    return SqlFacts(get_sessionmaker())


async def forget_expired_forever(facts: FactRepository, *, first: float = FIRST_AFTER,
                                 every: float = EVERY) -> None:
    await asyncio.sleep(first)
    while True:
        try:
            if n := await facts.forget_expired(datetime.now(UTC)):
                log.info("forgot %d facts that have expired", n)
        except Exception:
            log.warning("forgetting expired facts failed", exc_info=True)
        await asyncio.sleep(every)
