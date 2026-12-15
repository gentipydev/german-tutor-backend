"""Mirrors `topics`, `topic_steps` and `learner_topic_progress`
(supabase/migrations/20261215120000_topics.sql). Never creates them."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.learners.models import CEFR


class TopicRow(Base):
    __tablename__ = "topics"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger)
    level: Mapped[str] = mapped_column(CEFR)
    title_de: Mapped[str] = mapped_column(Text)
    title_en: Mapped[str] = mapped_column(Text)
    blurb_de: Mapped[str] = mapped_column(Text)
    blurb_en: Mapped[str] = mapped_column(Text)
    drawing: Mapped[str] = mapped_column(Text)
    minutes: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TopicStepRow(Base):
    __tablename__ = "topic_steps"

    topic_id: Mapped[str] = mapped_column(
        Text, ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)


class TopicProgressRow(Base):
    __tablename__ = "learner_topic_progress"

    learner_id: Mapped[UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), primary_key=True
    )
    topic_id: Mapped[str] = mapped_column(
        Text, ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True
    )
    best_correct: Mapped[int] = mapped_column(SmallInteger)
    best_total: Mapped[int] = mapped_column(SmallInteger)
    last_correct: Mapped[int] = mapped_column(SmallInteger)
    last_total: Mapped[int] = mapped_column(SmallInteger)
    times_done: Mapped[int] = mapped_column(server_default="1")
    first_done_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_done_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
