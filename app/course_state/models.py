"""The learner's course state, as stored
(supabase/migrations/20261217130000_course_practice.sql)."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Date, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class CourseCardRow(Base):
    """One card of the learner's: a review card's schedule (FSRS state) or a
    grammar card's mark, as the phone last wrote it (the latest edit wins)."""

    __tablename__ = "learner_course_cards"

    learner_id: Mapped[UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    state: Mapped[dict[str, Any]] = mapped_column(JSONB)
    edited_at: Mapped[datetime]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ActivityDayRow(Base):
    """One day of the learner's practice: seconds on the course's pages
    (offline), and live seconds as the phone saw them that day."""

    __tablename__ = "learner_activity_days"

    learner_id: Mapped[UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    seconds: Mapped[int] = mapped_column(server_default="0")
    live_seconds: Mapped[int] = mapped_column(server_default="0")
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
