"""Mirrors `public.tutor_sessions` and `public.session_turns`."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Identity,
    Numeric,
    SmallInteger,
    Text,
    case,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.learners.models import CEFR
from app.tutor.registry import NICO, TUTORS


class TutorSessionRow(Base):
    __tablename__ = "tutor_sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    learner_id: Mapped[UUID] = mapped_column(ForeignKey("learners.id", ondelete="CASCADE"))
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    ended_at: Mapped[datetime | None]
    end_reason: Mapped[str | None] = mapped_column(Text)
    upstream_session_id: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    voice: Mapped[str] = mapped_column(Text)
    level: Mapped[str] = mapped_column(CEFR)
    instructions: Mapped[str | None] = mapped_column(Text)
    billed_seconds: Mapped[Decimal | None] = mapped_column(Numeric)
    summary: Mapped[str | None] = mapped_column(Text)
    notes_for_next_time: Mapped[str | None] = mapped_column(Text)
    # The review after the session (app/brain/review.py); null: brain off.
    analysis_status: Mapped[str | None] = mapped_column(Text)
    analysis_attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    analysis_at: Mapped[datetime | None]
    # The learner's recap, for their notebook (written by the review, never
    # read by Nico). Deferred: loading a whole row never selects them.
    recap_de: Mapped[str | None] = mapped_column(Text, deferred=True)
    recap_en: Mapped[str | None] = mapped_column(Text, deferred=True)
    # A title for it, and what was said as one reads a dialogue: also for the
    # notebook alone, also by the review (app/brain/clean_copy.py).
    title_de: Mapped[str | None] = mapped_column(Text, deferred=True)
    title_en: Mapped[str | None] = mapped_column(Text, deferred=True)
    clean_lines: Mapped[list | None] = mapped_column(JSONB(none_as_null=True), deferred=True)
    # The next call, agreed in this one (app/brain/next_call.py), and what the
    # tutor asks then. Deferred, as the recap.
    next_call_at: Mapped[datetime | None] = mapped_column(deferred=True)
    next_question: Mapped[str | None] = mapped_column(Text, deferred=True)
    # The course (2026-12-17): the topic the call is about, "free" or
    # "mission" (a unit's Sprechzeit), how long it could run (null: no
    # limit), and for a mission what the learner managed (app/live/mission.py).
    topic_id: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text, server_default="free")
    limit_seconds: Mapped[int | None]
    mission_result: Mapped[dict | None] = mapped_column(JSONB)


def session_tutor():
    """Whose a session was, as SQL: the tutor's id, read off how the prompt
    stored with it starts (`registry.tutor_of_prompt`). Only the id leaves
    the database, never the prompt. One without a known opening was Nico's."""
    return case(
        *((TutorSessionRow.instructions.startswith(t.opening), t.id.value)
          for t in TUTORS.values()),
        else_=NICO.id.value,
    ).label("tutor")


class SessionTurnRow(Base):
    __tablename__ = "session_turns"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("tutor_sessions.id", ondelete="CASCADE")
    )
    seq: Mapped[int]
    speaker: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    start_ms: Mapped[int | None]
    end_ms: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
