"""The learner's appointments in the database and (for tests) in memory. Every
statement names the learner.

An appointment is a fact of its own kind and what its rehearsal needs. One is to
come at a time, and one call about a letter beside it: a new one takes the place
of the last of its sort that isn't over. One that is over stays, so that the
tutor's question isn't lost."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.appointments.models import (
    DAY_OVER_AFTER,
    OVER_AFTER,
    Appointment,
    AppointmentRow,
)
from app.appointments.situations import BY_ID, Situation, like
from app.core.db import get_sessionmaker, read_only
from app.facts.forget import delete_for_good
from app.facts.models import Fact, LearnerFactRow
from app.facts.repository import InMemoryFacts, fact_of
from app.learners.models import LearnerRow
from app.topics.schemas import Mission


class AppointmentRepository(Protocol):
    async def of(self, learner_id: UUID, now: datetime) -> list[Appointment]:
        """Theirs, the next one first; none that has expired."""

    async def get(self, learner_id: UUID, appointment_id: UUID,
                  now: datetime) -> Appointment | None: ...

    async def put(self, learner_id: UUID, appointment: Appointment, now: datetime) -> bool:
        """Writes it, in place of an earlier version and of the one of its sort that
        is still to come. False: the id is another learner's."""

    async def delete(self, learner_id: UUID, appointment_id: UUID) -> bool:
        """Whether there was one of theirs. Whatever could still name it to the tutor
        goes with it (app/facts/forget.py)."""


def _over(now: datetime):
    f = LearnerFactRow
    return f.happens_at + case((f.day_only, DAY_OVER_AFTER), else_=OVER_AFTER) <= now


def appointments_statement(learner_id: UUID, now: datetime):
    a, f = AppointmentRow, LearnerFactRow
    return (select(a, f).join(f, f.id == a.fact_id)
            .where(a.learner_id == learner_id, f.learner_id == learner_id, f.expires_at > now)
            .order_by(f.happens_at, a.id))


def replaced_statement(learner_id: UUID, appointment_id: UUID, situation: Situation,
                       now: datetime):
    """The facts that go when this one is written: its own from before, and the
    appointments of its sort still to come. Theirs go with them."""
    a, f = AppointmentRow, LearnerFactRow
    before = select(a.fact_id).where(a.learner_id == learner_id, a.id == appointment_id)
    to_come = (select(a.fact_id).join(f, f.id == a.fact_id)
               .where(a.learner_id == learner_id, a.situation.in_(like(situation)),
                      ~_over(now)))
    return (delete(f).where(f.learner_id == learner_id,
                            f.id.in_(before.union_all(to_come)))
            .execution_options(synchronize_session=False))


def delete_statement(learner_id: UUID, appointment_id: UUID):
    a, f = AppointmentRow, LearnerFactRow
    mine = select(a.fact_id).where(a.learner_id == learner_id, a.id == appointment_id)
    return (delete(f).where(f.learner_id == learner_id, f.id.in_(mine)).returning(f.id)
            .execution_options(synchronize_session=False))


def _appointment(row: AppointmentRow, fact: LearnerFactRow) -> Appointment | None:
    """None: a place this server doesn't know (any more)."""
    if row.situation not in BY_ID:
        return None
    mission = None
    if row.mission is not None:
        try:
            mission = Mission.model_validate(row.mission)
        except ValidationError:
            pass  # from another version: the situation's own wording counts
    return Appointment(row.id, row.situation, fact_of(fact), mission)


class SqlAppointments:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._reads = read_only(sessions)

    async def of(self, learner_id: UUID, now: datetime) -> list[Appointment]:
        async with self._reads() as db:
            rows = (await db.execute(appointments_statement(learner_id, now))).all()
        return [a for row in rows if (a := _appointment(*row)) is not None]

    async def get(self, learner_id: UUID, appointment_id: UUID,
                  now: datetime) -> Appointment | None:
        return next((a for a in await self.of(learner_id, now) if a.id == appointment_id), None)

    async def put(self, learner_id: UUID, appointment: Appointment, now: datetime) -> bool:
        a, fact = appointment, appointment.fact
        async with self._sessions() as db, db.begin():
            # One of the learner's writes after the other.
            await db.execute(select(LearnerRow.id).where(LearnerRow.id == learner_id)
                             .with_for_update(key_share=True))
            whose = await db.scalar(select(AppointmentRow.learner_id)
                                    .where(AppointmentRow.id == a.id))
            if whose not in (None, learner_id):
                return False
            await db.execute(replaced_statement(learner_id, a.id, a.situation, now))
            db.add(LearnerFactRow(
                id=fact.id, learner_id=learner_id, kind=fact.kind, text_de=fact.text_de,
                happens_at=fact.happens_at, day_only=fact.day_only,
                expires_at=fact.expires_at, asked_at=fact.asked_at))
            await db.flush()
            await db.execute(pg_insert(AppointmentRow).values(
                id=a.id, fact_id=fact.id, learner_id=learner_id, situation=a.situation_id,
                mission=a.mission.model_dump(mode="json") if a.mission else None))
        return True

    async def delete(self, learner_id: UUID, appointment_id: UUID) -> bool:
        async with self._sessions() as db, db.begin():
            return await delete_for_good(db, learner_id,
                                         delete_statement(learner_id, appointment_id))


class InMemoryAppointments:
    """The same, for tests; its facts are the test's `InMemoryFacts`."""

    def __init__(self, facts: InMemoryFacts | None = None) -> None:
        self.facts = facts or InMemoryFacts()
        self.rows: dict[UUID, tuple[UUID, Appointment]] = {}

    def _fact(self, a: Appointment) -> Fact | None:
        return self.facts.rows.get(a.fact.id, (None, None))[1]

    async def of(self, learner_id: UUID, now: datetime) -> list[Appointment]:
        mine = [Appointment(a.id, a.situation_id, fact, a.mission)
                for who, a in self.rows.values()
                if who == learner_id and (fact := self._fact(a)) and fact.expires_at > now]
        return sorted(mine, key=lambda a: a.at)

    async def get(self, learner_id: UUID, appointment_id: UUID,
                  now: datetime) -> Appointment | None:
        return next((a for a in await self.of(learner_id, now) if a.id == appointment_id), None)

    async def put(self, learner_id: UUID, appointment: Appointment, now: datetime) -> bool:
        if self.rows.get(appointment.id, (learner_id,))[0] != learner_id:
            return False
        for old in await self.of(learner_id, now):
            same_sort = old.situation.letter == appointment.situation.letter
            if old.id == appointment.id or (same_sort and old.over_at > now):
                del self.rows[old.id], self.facts.rows[old.fact.id]  # (they deleted nothing)
        self.facts.add(learner_id, appointment.fact)
        self.rows[appointment.id] = (learner_id, appointment)
        return True

    async def delete(self, learner_id: UUID, appointment_id: UUID) -> bool:
        who, a = self.rows.get(appointment_id, (None, None))
        if a is None or who != learner_id:
            return False
        del self.rows[appointment_id]
        await self.facts.delete(learner_id, a.fact.id)
        return True


def get_appointments() -> AppointmentRepository:
    return SqlAppointments(get_sessionmaker())
