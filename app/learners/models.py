"""Mirrors `public.learners` (see supabase/migrations/). Never creates it."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ARRAY, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import ENUM, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

CEFR = ENUM(
    "A0", "A1", "A2", "B1", "B2", "C1", "C2", name="cefr_level", create_type=False
)


class LearnerRow(Base):
    __tablename__ = "learners"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    display_name: Mapped[str | None] = mapped_column(Text)
    native_language: Mapped[str | None] = mapped_column(Text)
    other_languages: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    timezone: Mapped[str | None] = mapped_column(Text)
    level: Mapped[str] = mapped_column(CEFR, server_default="A1")
    level_source: Mapped[str] = mapped_column(Text, server_default="default")
    target_level: Mapped[str | None] = mapped_column(CEFR)
    target_date: Mapped[date | None]
    goals: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    exam: Mapped[str | None] = mapped_column(Text)
    goal_note: Mapped[str | None] = mapped_column(Text)
    topics: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    daily_goal_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    onboarded_at: Mapped[datetime | None]
    # When each field (and `preferences.<key>`) was last edited: the latest
    # edit wins (LearnerPatch.apply).
    edited_at: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
