"""What a topic is made of, and what the topic routes return.

A topic is a short run of steps: its words, a dialogue, then exercises. The
step types below validate the content (content.json, and the rows read back
from `topic_steps`), so the app never gets a step it can't show. Everything
the learner reads is German, with English for A0–A1 (`help`); every option
list has its right answer first (the app shuffles)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.learners.schemas import CefrLevel

SLOT = "___"

Article = Literal["der", "die", "das"]
Pos = Literal["noun", "verb", "adjective", "adverb", "phrase", "other"]
Drawing = Literal["bakery", "doctor", "weekend", "station"]

_Text = Annotated[str, Field(min_length=1, max_length=200)]
_Short = Annotated[str, Field(min_length=1, max_length=80)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Word(_Strict):
    """A key word: as it's written (a noun without its article), its
    article if it's a noun, and what it means."""

    de: Annotated[str, Field(min_length=1, max_length=60)]
    article: Article | None = None
    pos: Pos
    plural: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    en: _Short

    @model_validator(mode="after")
    def _noun_has_article(self) -> "Word":
        if (self.pos == "noun") != (self.article is not None):
            raise ValueError("a noun has an article, and only a noun")
        if self.plural is not None and self.pos != "noun":
            raise ValueError("only a noun has a plural")
        return self


class WordsStep(_Strict):
    kind: Literal["words"] = "words"
    words: Annotated[list[Word], Field(min_length=6, max_length=8)]


class Partner(_Strict):
    """Who the learner talks with: how the dialogue names them."""

    de: _Short
    en: _Short


class Choice(_Strict):
    de: _Text
    en: _Text


class Line(_Strict):
    """One line of the dialogue: the partner's, the learner's own (shown as
    theirs), or a point where the learner picks their reply from three, the
    right one first."""

    who: Literal["partner", "learner"]
    de: _Text | None = None
    en: _Text | None = None
    choices: Annotated[list[Choice], Field(min_length=3, max_length=3)] | None = None

    @model_validator(mode="after")
    def _said_or_chosen(self) -> "Line":
        said = self.de is not None and self.en is not None
        if self.choices is None and not said:
            raise ValueError("a line says something, in German and English")
        if self.choices is not None and (self.who != "learner" or self.de or self.en):
            raise ValueError("only a learner's line has choices, and nothing else")
        if self.choices is not None and len({c.de for c in self.choices}) != 3:
            raise ValueError("three different replies")
        return self


class DialogueStep(_Strict):
    kind: Literal["dialogue"] = "dialogue"
    partner: Partner
    lines: Annotated[list[Line], Field(min_length=4, max_length=16)]

    @model_validator(mode="after")
    def _three_or_four_choices(self) -> "DialogueStep":
        if not 3 <= self.choice_points <= 4:
            raise ValueError("a dialogue asks for the learner's reply 3 or 4 times")
        if self.lines[0].who != "partner":
            raise ValueError("the partner speaks first")
        return self

    @property
    def choice_points(self) -> int:
        return sum(1 for line in self.lines if line.choices is not None)


class GapStep(_Strict):
    """A sentence with one gap; three words for it, the right one first."""

    kind: Literal["gap"] = "gap"
    sentence: _Text
    options: Annotated[list[_Short], Field(min_length=3, max_length=3)]
    en: _Text

    @model_validator(mode="after")
    def _one_gap(self) -> "GapStep":
        if self.sentence.count(SLOT) != 1:
            raise ValueError("a gap sentence has one gap")
        if len(set(self.options)) != len(self.options):
            raise ValueError("three different words")
        return self


class BuildStep(_Strict):
    """A sentence with slots; its tiles in the right order."""

    kind: Literal["build"] = "build"
    sentence: _Text
    tiles: Annotated[list[_Short], Field(min_length=2, max_length=5)]
    en: _Text

    @model_validator(mode="after")
    def _a_tile_per_slot(self) -> "BuildStep":
        if self.sentence.count(SLOT) != len(self.tiles):
            raise ValueError("one tile per slot")
        if len(set(self.tiles)) != len(self.tiles):
            raise ValueError("different tiles")
        return self


class ArticleStep(_Strict):
    """der, die or das for a noun."""

    kind: Literal["article"] = "article"
    noun: Annotated[str, Field(min_length=1, max_length=60)]
    article: Article
    en: _Short


class Pair(_Strict):
    de: _Short
    en: _Short


class MatchStep(_Strict):
    """Words and what they mean, to put together."""

    kind: Literal["match"] = "match"
    pairs: Annotated[list[Pair], Field(min_length=3, max_length=5)]

    @model_validator(mode="after")
    def _different(self) -> "MatchStep":
        if len({p.de for p in self.pairs}) != len(self.pairs) or len(
            {p.en for p in self.pairs}
        ) != len(self.pairs):
            raise ValueError("every word and every meaning once")
        return self


Step = Annotated[
    WordsStep | DialogueStep | GapStep | BuildStep | ArticleStep | MatchStep,
    Field(discriminator="kind"),
]


def questions_in(step: WordsStep | DialogueStep | GapStep | BuildStep | ArticleStep
                 | MatchStep) -> int:
    """How many answers of the learner's a step scores: each reply picked, each
    gap, sentence and article, each pair. The words are only met."""
    match step:
        case WordsStep():
            return 0
        case DialogueStep():
            return step.choice_points
        case MatchStep():
            return len(step.pairs)
        case _:
            return 1


class TopicContent(_Strict):
    """One topic as authored (content.json) and stored (`topics` +
    `topic_steps`)."""

    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]
    level: CefrLevel
    title_de: _Short
    title_en: _Short
    blurb_de: Annotated[str, Field(min_length=1, max_length=120)]
    blurb_en: Annotated[str, Field(min_length=1, max_length=120)]
    drawing: Drawing
    minutes: Annotated[int, Field(ge=1, le=30)]
    steps: Annotated[list[Step], Field(min_length=8, max_length=10)]

    @model_validator(mode="after")
    def _words_then_dialogue(self) -> "TopicContent":
        if [s.kind for s in self.steps[:2]] != ["words", "dialogue"]:
            raise ValueError("a topic starts with its words, then its dialogue")
        if any(s.kind in ("words", "dialogue") for s in self.steps[2:]):
            raise ValueError("after the dialogue: exercises only")
        return self

    @property
    def questions(self) -> int:
        return sum(questions_in(s) for s in self.steps)

    @property
    def words(self) -> list[Word]:
        return [w for s in self.steps if isinstance(s, WordsStep) for w in s.words]


# ---- What the routes return ------------------------------------------------------------

class Progress(BaseModel):
    """A learner's results in one topic: their best (by share right), their
    last, and how often they finished it."""

    best_correct: int
    best_total: int
    last_correct: int
    last_total: int
    times_done: int
    first_done_at: datetime
    last_done_at: datetime


class TopicSummary(BaseModel):
    id: str
    level: CefrLevel
    title_de: str
    title_en: str
    blurb_de: str
    blurb_en: str
    drawing: Drawing
    minutes: int
    step_count: int
    questions: int
    progress: Progress | None  # theirs; null until they finish it once


class TopicList(BaseModel):
    help: bool  # English help lines, for A0 and A1 only
    topics: list[TopicSummary]


class TopicDetail(TopicSummary):
    help: bool
    steps: list[Step]
    saved: list[str]  # its words the learner has kept in their notebook


class ProgressIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    correct: Annotated[int, Field(ge=0, le=1000)]
    total: Annotated[int, Field(ge=1, le=1000)]


class ProgressOut(BaseModel):
    progress: Progress
    improved: bool  # better than their best before (false the first time)
    first: bool  # the first time they finished it


class SaveWordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lemma: Annotated[str, Field(min_length=1, max_length=60)]


class SaveWordOut(BaseModel):
    status: Literal["saved", "already"]
    saved_at: datetime | None  # when it was kept (now, or before)
