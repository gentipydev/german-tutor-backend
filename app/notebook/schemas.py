"""What the notebook's routes return (NOTEBOOK_HANDOFF.md §2.1). Timestamps are
ISO 8601 with an offset. Only what the learner sees: never the system prompt,
the model, Nico's summary or notes, or any telemetry."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.learners.schemas import CefrLevel
from app.tutor.registry import TutorId

# A conversation's review, as the app shows it (rules.status_of):
# done: reviewed, so its recap and corrections show; reviewing: still to come;
# none: there won't be one (the brain was off, too short, or it gave up).
Status = Literal["done", "reviewing", "none"]

# Whose it was: left out for Nico, so an answer about his conversations is what
# it was before there was a choice.
Whose = Annotated[TutorId | None, Field(exclude_if=lambda v: v is None)]

# In writing, not in a call; left out for a call, as above.
Written = Annotated[bool, Field(exclude_if=lambda v: not v)]

# What it was about, in two to four words ("Kuchen und Weihnachten"), by the
# review; left out if there is none, as for every conversation before 2026-12-26.
Title = Annotated[str | None, Field(exclude_if=lambda v: v is None)]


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
    title_de: Title = None
    title_en: Title = None
    recap_de: str | None = None
    recap_en: str | None = None
    tutor: Whose = None
    written: Written = False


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
    # How it came: the tutor taught it, the learner asked, asked to keep it,
    # or it came with a topic they finished.
    source: Literal["taught", "asked", "saved", "topic"]
    # The topic it belongs to ("Aus dem Thema: Im Supermarkt"), whatever its
    # source; null: none (or a topic that is gone).
    topic_id: str | None = None
    topic_title: str | None = None
    saved: bool
    saved_at: datetime | None
    times_seen: int
    first_seen_at: datetime
    last_seen_at: datetime
    new: bool  # first met in the latest conversation
    tutor: Whose = None  # who they first met it with
    # The conversation they first met it in, what that is called, and a sentence of it
    # with the word (app/notebook/example.py); each left out if there is none.
    talk_id: Annotated[UUID | None, Field(exclude_if=lambda v: v is None)] = None
    talk_title: Title = None
    sentence: Annotated[str | None, Field(exclude_if=lambda v: v is None)] = None


class WordPage(BaseModel):
    items: list[WordItem]
    next: str | None


class Example(BaseModel):
    said: str
    correct: str


class Mastery(BaseModel):
    """How far a pattern is from "Geschafft" (where the rules are learnt), which takes both:

    - speaking (app/brain/mastery.py): used right on `days` of the
      `days_needed` different days, `uses` of the `uses_needed` times, both
      since the last slip. `spoken`: that is enough;
    - practice (app/grammar/practice.py). `practised`: that is enough."""

    days: int
    days_needed: int
    uses: int
    uses_needed: int
    spoken: bool
    practised: bool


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
    # For an app that follows the grammar path; left out for any other.
    mastery: Annotated[Mastery | None, Field(exclude_if=lambda v: v is None)] = None


class Practice(BaseModel):
    practising: list[Pattern]
    improving: list[Pattern]
    mastered: list[Pattern]


class ConversationItem(BaseModel):
    id: UUID
    started_at: datetime
    minutes: int
    status: Status
    title_de: Title = None
    title_en: Title = None
    recap_de: str | None = None
    recap_en: str | None = None
    corrections: int
    words: int
    tutor: Whose = None
    written: Written = False


class ConversationPage(BaseModel):
    items: list[ConversationItem]
    next: str | None


class Turn(BaseModel):
    """A line of the conversation. A call's are cleaned up: `seq` is the first of the
    stored lines it was made of, so the numbers have gaps."""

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
    title_de: Title = None
    title_en: Title = None
    recap_de: str | None = None
    recap_en: str | None = None
    turns: list[Turn]
    marks: list[Mark]
    words: list[ConversationWord]
    tutor: Whose = None
    written: Written = False
