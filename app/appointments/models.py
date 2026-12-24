"""Mirrors `public.appointments` (supabase/migrations/20261224100000_…). Never
creates it."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.appointments.situations import BY_ID, Situation
from app.core.db import Base
from app.facts.models import Fact
from app.topics.schemas import Mission

# When an appointment is over: an hour after its time, or, when only its day is
# known (its noon is kept), in the evening of that day.
OVER_AFTER = timedelta(hours=1)
DAY_OVER_AFTER = timedelta(hours=6)


@dataclass(frozen=True)
class Appointment:
    id: UUID
    situation_id: str
    fact: Fact
    # The learner's own wording; None: the situation's.
    mission: Mission | None = None

    @property
    def situation(self) -> Situation:
        return BY_ID[self.situation_id]

    @property
    def at(self) -> datetime:
        assert self.fact.happens_at is not None  # a plan has its date
        return self.fact.happens_at

    @property
    def over_at(self) -> datetime:
        return self.at + (DAY_OVER_AFTER if self.fact.day_only else OVER_AFTER)


class AppointmentRow(Base):
    __tablename__ = "appointments"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    fact_id: Mapped[UUID] = mapped_column(ForeignKey("learner_facts.id", ondelete="CASCADE"))
    learner_id: Mapped[UUID] = mapped_column(ForeignKey("learners.id", ondelete="CASCADE"))
    situation: Mapped[str] = mapped_column(Text)
    mission: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
