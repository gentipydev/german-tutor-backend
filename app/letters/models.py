"""`public.letters` (supabase/migrations/20261224180000_letters.sql)."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import ForeignKey, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

Status = Literal["waiting", "marking", "marked", "failed"]


class LetterRow(Base):
    __tablename__ = "letters"

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    learner_id: Mapped[UUID] = mapped_column(ForeignKey("learners.id", ondelete="CASCADE"))
    task: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    seconds: Mapped[int]
    status: Mapped[str] = mapped_column(Text, server_default="waiting")
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    touched_at: Mapped[datetime] = mapped_column(server_default=func.now())
    sheet: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    points: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    marks: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    handed_in_at: Mapped[datetime] = mapped_column(server_default=func.now())
    marked_at: Mapped[datetime | None]


@dataclass(frozen=True)
class Letter:
    """One letter of a learner's. `body` is empty once its words are forgotten
    (app/sessions/forget.py); what the marking made of it stays."""

    id: UUID
    learner_id: UUID
    task: str
    body: str
    seconds: int
    status: Status
    handed_in_at: datetime
    attempts: int = 0
    touched_at: datetime | None = None
    marked_at: datetime | None = None
    sheet: dict[str, Any] | None = None
    points: list[dict[str, Any]] = field(default_factory=list)
    marks: list[dict[str, Any]] = field(default_factory=list)
