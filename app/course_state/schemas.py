"""The course state's routes' bodies."""

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.notebook.schemas import Pattern

# A card's key: "<kind>:<id>", e.g. "word:baecker/brot", "line:baecker/l3",
# "nb:412", "fix:case.accusative/3f2a", "g:case.accusative". The phone
# names them; the server only keeps them.
CARD_KEY = re.compile(r"^[a-z]{1,8}:\S{1,200}$")

MAX_CARDS = 300  # in one request
MAX_STATE = 2000  # characters of one card's state


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CardIn(_Strict):
    key: Annotated[str, Field(max_length=209)]
    state: dict[str, Any]
    edited_at: datetime

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        if not CARD_KEY.match(v):
            raise ValueError("a card key is <kind>:<id>")
        return v

    @field_validator("state")
    @classmethod
    def _small(cls, v: dict[str, Any]) -> dict[str, Any]:
        import json
        if len(json.dumps(v, separators=(",", ":"))) > MAX_STATE:
            raise ValueError("a card's state is small")
        return v


class CardsIn(_Strict):
    cards: Annotated[list[CardIn], Field(min_length=1, max_length=MAX_CARDS)]


class CardsOut(BaseModel):
    stored: int  # how many were newer than what was kept


class DayIn(_Strict):
    day: date
    seconds: Annotated[int, Field(ge=0, le=86400)] = 0
    live_seconds: Annotated[int, Field(ge=0, le=86400)] = 0


class DaysIn(_Strict):
    days: Annotated[list[DayIn], Field(min_length=1, max_length=31)]


class DaysOut(BaseModel):
    stored: int


class Card(BaseModel):
    key: str
    state: dict[str, Any]
    edited_at: datetime


class Day(BaseModel):
    day: date
    seconds: int
    live_seconds: int


class ReviewWord(BaseModel):
    """A word the tutor taught or the learner asked about (the notebook's),
    for the review."""

    id: int
    lemma: str
    pos: str
    article: str | None = None
    gloss: str | None = None
    source: Literal["taught", "asked"]


class CourseState(BaseModel):
    """GET /v1/me/course: everything the phone needs for Wiederholen and
    Heute that it doesn't make itself: its cards and days as last sent (a
    new phone starts where the last one was), the notebook's words to
    review, and the patterns the brain keeps (as the notebook's Üben shows
    them, examples included)."""

    cards: list[Card]
    days: list[Day]
    words: list[ReviewWord]
    patterns: list[Pattern]
