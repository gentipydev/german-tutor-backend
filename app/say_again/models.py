"""Mirrors `public.session_sentences`
(supabase/migrations/20261222193107_say_again.sql). Never creates it."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, LargeBinary, SmallInteger, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


@dataclass(frozen=True)
class Sentence:
    """One of the learner's sentences: what they said of it, and how it is
    right, whole."""

    pattern_key: str
    said: str
    sentence: str


class SentenceRow(Base):
    __tablename__ = "session_sentences"

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("tutor_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    ord: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    learner_id: Mapped[UUID] = mapped_column(ForeignKey("learners.id", ondelete="CASCADE"))
    pattern_key: Mapped[str] = mapped_column(Text)
    said: Mapped[str] = mapped_column(Text)
    sentence: Mapped[str] = mapped_column(Text)
    voice: Mapped[str | None] = mapped_column(Text)
    voice_at: Mapped[datetime | None]
    voice_tries: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    clip: Mapped[bytes | None] = mapped_column(LargeBinary)
    clip_samples: Mapped[int | None]
    practised_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
