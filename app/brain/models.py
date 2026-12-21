"""Mirrors `learner_mistakes`, `learner_words` and `session_findings`
(supabase/migrations/20261209120000_nicos_brain.sql; `learner_words.topic_id`
and the source "topic": 20261217100000_course_schema.sql; the evidence of
`learner_mistakes`: 20261221170000_rule_evidence.sql). Never creates them."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, Float, ForeignKey, Identity, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class LearnerMistakeRow(Base):
    __tablename__ = "learner_mistakes"

    learner_id: Mapped[UUID] = mapped_column(
        ForeignKey("learners.id", ondelete="CASCADE"), primary_key=True
    )
    pattern_key: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text)
    examples: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    occurrences: Mapped[int] = mapped_column(server_default="0")
    sessions_seen: Mapped[int] = mapped_column(server_default="0")
    correct_uses: Mapped[int] = mapped_column(server_default="0")
    clean_sessions: Mapped[int] = mapped_column(server_default="0")
    status: Mapped[str] = mapped_column(Text, server_default="active")
    first_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("tutor_sessions.id", ondelete="SET NULL")
    )
    # The evidence since the last slip, and when a mastered pattern is looked
    # at again (20261221170000_rule_evidence.sql; app/brain/mastery.py).
    slipped_at: Mapped[datetime | None]
    clean_uses: Mapped[int] = mapped_column(server_default="0")
    clean_days: Mapped[int] = mapped_column(server_default="0")
    clean_since: Mapped[datetime | None]
    last_clean_at: Mapped[datetime | None]
    clean_after: Mapped[int | None]
    resolved_at: Mapped[datetime | None]
    recheck_at: Mapped[datetime | None]
    # When the old count (`status`, `clean_sessions`) last changed: `updated_at`
    # moves with the evidence, too.
    counted_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LearnerWordRow(Base):
    __tablename__ = "learner_words"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    learner_id: Mapped[UUID] = mapped_column(ForeignKey("learners.id", ondelete="CASCADE"))
    lemma: Mapped[str] = mapped_column(Text)
    lemma_key: Mapped[str] = mapped_column(Text)
    pos: Mapped[str] = mapped_column(Text, server_default="other")
    article: Mapped[str | None] = mapped_column(Text)
    plural: Mapped[str | None] = mapped_column(Text)
    gloss: Mapped[str | None] = mapped_column(Text)
    example: Mapped[str | None] = mapped_column(Text)
    # taught, asked, saved, or topic (it came with a finished topic).
    source: Mapped[str] = mapped_column(Text)
    # The topic it belongs to (the first one that brought it); null: none.
    topic_id: Mapped[str | None] = mapped_column(Text)
    saved_at: Mapped[datetime | None]
    times_seen: Mapped[int] = mapped_column(server_default="1")
    first_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    first_session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("tutor_sessions.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SessionFindingRow(Base):
    __tablename__ = "session_findings"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("tutor_sessions.id", ondelete="CASCADE")
    )
    learner_id: Mapped[UUID] = mapped_column(ForeignKey("learners.id", ondelete="CASCADE"))
    turn_seq: Mapped[int]
    ord: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    kind: Mapped[str] = mapped_column(Text)
    pattern_key: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    confidence: Mapped[float | None] = mapped_column(Float)
    rejected: Mapped[bool] = mapped_column(server_default="false")
    model: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
