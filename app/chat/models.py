"""What a written conversation is made of, and `public.answer_reports`
(supabase/migrations/20261224120000_text_talk.sql). The conversation itself is a
`tutor_sessions` row with the mode "text" and its `session_turns`."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import BigInteger, ForeignKey, Identity, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.learners.schemas import Learner
from app.notebook.repository import FindingRow
from app.tutor.registry import Tutor, tutor_of_prompt

Speaker = Literal["tutor", "learner"]
Reason = Literal["wrong", "offensive", "other"]


class AnswerReportRow(Base):
    __tablename__ = "answer_reports"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    learner_id: Mapped[UUID] = mapped_column(ForeignKey("learners.id", ondelete="CASCADE"))
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("tutor_sessions.id", ondelete="CASCADE")
    )
    turn_seq: Mapped[int]
    reason: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


@dataclass(frozen=True)
class Line:
    seq: int
    speaker: Speaker
    text: str
    at: datetime


@dataclass(frozen=True)
class Talk:
    """A conversation in writing: its prompt, written once as it began, and every
    line, the oldest first (at least one; none: it isn't stored yet)."""

    id: UUID
    instructions: str
    lines: tuple[Line, ...] = ()
    level: str | None = None  # the learner's when it was stored: its prompt is for that one

    @property
    def tutor(self) -> Tutor:
        return tutor_of_prompt(self.instructions)

    @property
    def began(self) -> Line | None:
        """His first line, if the page began with one."""
        return self.lines[0] if self.lines and self.lines[0].speaker == "tutor" else None

    def quiet_since(self, now: datetime, quiet: timedelta) -> bool:
        """Nobody has written for so long that the next message begins a new one."""
        return bool(self.lines) and self.lines[-1].at <= now - quiet

    def is_for(self, learner: Learner) -> bool:
        """Whether its prompt still fits them: the same tutor, at their level. (A new
        level ends the open one, `SqlLearnerRepository.update`. An answer that was on its
        way just then is stored in a new one, with the prompt of the level before.)"""
        return self.tutor == learner.tutor and self.level in (None, learner.level)


@dataclass(frozen=True)
class Kept:
    """A message and its answer as they were stored, for good."""

    session_id: UUID
    message: Line
    answer: Line


@dataclass(frozen=True)
class Shown:
    """The page: the newest lines with this tutor, the oldest first, with the
    conversation each is of, what the analyzer found in those conversations, and
    which answers were reported (conversation and line)."""

    lines: tuple[tuple[UUID, Line], ...] = ()
    open: bool = False  # the newest line's conversation hasn't ended
    findings: tuple[FindingRow, ...] = ()
    reported: frozenset[tuple[UUID, int]] = frozenset()
