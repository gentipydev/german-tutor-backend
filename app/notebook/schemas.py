"""What the notebook's routes return (NOTEBOOK_HANDOFF.md §2.1). Timestamps are
ISO 8601 with an offset. Only what the learner sees: never the system prompt,
the model, Nico's summary or notes, or any telemetry."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.learners.schemas import CefrLevel

# A conversation's review, as the app shows it (rules.status_of):
# done: reviewed, so its recap and corrections show; reviewing: still to come;
# none: there won't be one (the brain was off, too short, or it gave up).
Status = Literal["done", "reviewing", "none"]


class Stats(BaseModel):
    conversations: int
    minutes: int
    words: int
    saved: int
    practising: int
    improving: int
    mastered: int


class Latest(BaseModel):
    id: UUID
    started_at: datetime
    minutes: int
    status: Status
    recap_de: str | None = None
    recap_en: str | None = None


class PatternRef(BaseModel):
    key: str
    label_de: str


class NotebookOverview(BaseModel):
    name: str | None  # how the transcript labels the learner's lines
    level: CefrLevel
    help: bool  # English help lines, for A0 and A1 only
    stats: Stats
    latest: Latest | None
    just_mastered: list[PatternRef]
    up_next: PatternRef | None
    reviewing: bool  # a conversation that ended minutes ago is being reviewed


class WordItem(BaseModel):
    id: int
    lemma: str
    article: str | None
    pos: str
    gloss: str | None
    source: Literal["taught", "asked", "saved"]
    saved: bool
    saved_at: datetime | None
    times_seen: int
    first_seen_at: datetime
    last_seen_at: datetime
    new: bool  # first met in the latest conversation


class WordPage(BaseModel):
    items: list[WordItem]
    next: str | None


class Example(BaseModel):
    said: str
    correct: str


class Pattern(BaseModel):
    key: str
    label_de: str
    description_de: str
    description_en: str
    status: Literal["active", "improving", "resolved"]
    occurrences: int
    sessions_seen: int
    correct_uses: int
    clean_sessions: int
    last_seen_at: datetime
    examples: list[Example]  # newest first


class Practice(BaseModel):
    practising: list[Pattern]
    improving: list[Pattern]
    mastered: list[Pattern]


class ConversationItem(BaseModel):
    id: UUID
    started_at: datetime
    minutes: int
    status: Status
    recap_de: str | None = None
    recap_en: str | None = None
    corrections: int
    words: int


class ConversationPage(BaseModel):
    items: list[ConversationItem]
    next: str | None


class Turn(BaseModel):
    seq: int
    speaker: Literal["tutor", "learner"]
    text: str


class Mark(BaseModel):
    """A correction the review kept, and where its words are in the line.
    `start`/`end` are character offsets into that turn's text; both are null
    when the words weren't found there (the app shows it under the line)."""

    turn_seq: int
    start: int | None
    end: int | None
    said: str
    correct: str
    key: str
    label_de: str
    description_de: str
    description_en: str
    tutor_corrected: bool


class ConversationWord(BaseModel):
    lemma: str
    article: str | None
    gloss: str | None
    source: Literal["taught", "asked", "saved"]
    turn_seq: int | None


class ConversationDetail(BaseModel):
    id: UUID
    started_at: datetime
    minutes: int
    status: Status
    recap_de: str | None = None
    recap_en: str | None = None
    turns: list[Turn]
    marks: list[Mark]
    words: list[ConversationWord]
