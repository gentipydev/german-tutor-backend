"""What the tutor knows about a learner's life, one short sentence each.
Mirrors `public.learner_facts` (supabase/migrations/20261224100000_…).
Never creates it.

`new_fact` is the only way to one: what is private, too long or not a plain
line gives none."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, get_args
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.facts.private import is_private, only_hints

# appointment: one of the learner's own (app/appointments/), in our words. The
# others are what they told the tutor: a plan with its day, people (in general,
# never anything private of theirs), work, home, what they like. A new one needs
# no migration.
Kind = Literal["appointment", "plan", "people", "work", "home", "likes"]
KINDS: frozenset[str] = frozenset(get_args(Kind))

MAX_CHARS = 120
# What has a day.
DATED = ("appointment", "plan")
# A plan is over two weeks after its date; anything else is asked about anew
# after half a year.
PLAN_KEPT = timedelta(days=14)
OTHER_KEPT = timedelta(days=180)
# How far ahead a plan may be.
PLAN_AHEAD = timedelta(days=366)


@dataclass(frozen=True)
class Fact:
    id: UUID
    kind: str
    text_de: str
    expires_at: datetime
    happens_at: datetime | None = None
    day_only: bool = False
    asked_at: datetime | None = None
    created_at: datetime | None = None


class LearnerFactRow(Base):
    __tablename__ = "learner_facts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    learner_id: Mapped[UUID] = mapped_column(ForeignKey("learners.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    text_de: Mapped[str] = mapped_column(Text)
    happens_at: Mapped[datetime | None]
    day_only: Mapped[bool] = mapped_column(server_default="false")
    expires_at: Mapped[datetime]
    asked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


def new_fact(kind: str, text_de: str, now: datetime, *, happens_at: datetime | None = None,
             day_only: bool = False, ours: bool = False) -> Fact | None:
    """A fact that may be kept, or None. `ours`: the sentence is one of our own
    ("Termin bei der Ausländerbehörde": the kind of place and nothing more),
    never a learner's or a model's words."""
    text = " ".join(text_de.split())
    if kind not in KINDS or not text or len(text) > MAX_CHARS or set(text) & set("<>{}[]"):
        return None
    if not ours and (is_private(text) or only_hints(text)):
        return None
    if kind in DATED:
        if happens_at is None or not now - PLAN_KEPT < happens_at <= now + PLAN_AHEAD:
            return None
        return Fact(uuid4(), kind, text, happens_at + PLAN_KEPT, happens_at, day_only,
                    created_at=now)
    return Fact(uuid4(), kind, text, now + OTHER_KEPT, created_at=now)
