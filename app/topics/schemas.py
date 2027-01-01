"""What a topic is made of, and what the topic routes return.

A topic comes in one of two formats:

- **training** (A0–A2, and B1's units): its words, a dialogue, then exercises. As a unit
  of the course (2026-12-17) it also has its dialogue to listen to
  (`listen`), listening exercises among the others (`hear_pick`,
  `hear_build`, `hear_word`), a grammar card that fits it (`grammar`), and
  `course`: its place in its level and the mission of its Sprechzeit;
- **prepare** ("Gespräch vorbereiten", B1–C2): a text to read with a few
  questions, key expressions, exercises, then the arguments for both sides
  of the question.

The step types below validate the content (content/topics/, and the rows read
back from `topic_steps`), so the app never gets a step it can't show.
Everything the learner reads is German, with English for the help levels;
every option list has its right answer first (the app shuffles). How long
and how hard each level's topics are is in app/topics/spec.py."""

import re
from datetime import datetime
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.learners.schemas import CefrLevel
from app.pieces.checks import CARD_LEVELS, finished, sign_findings

SLOT = "___"

Article = Literal["der", "die", "das"]
Pos = Literal["noun", "verb", "adjective", "adverb", "phrase", "other"]
Format = Literal["training", "prepare"]

# What a preparation's exercise practises (B1–C2): the app names it above
# the exercise.
Skill = Literal["connector", "opinion", "register", "order", "expression", "synonym",
                "idiom", "style"]

# A topic's id, as routes and the live call's `?topic=` take it.
TOPIC_ID = re.compile(r"^[a-z][a-z0-9_]{1,40}$")

# A drawing's id: the app draws the ones it knows and nothing for any other,
# so new content never breaks an older app.
DrawingId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]

# A word's or a dialogue line's id within its topic: what its recording is
# named after (`<topic>/w_<id>`, `<topic>/l_<id>`), so it stays when the
# text around it moves.
ClipId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,30}$")]

_Text = Annotated[str, Field(min_length=1, max_length=200)]
_Short = Annotated[str, Field(min_length=1, max_length=80)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# A field that is only there when it is set: what apps from before it are
# served stays byte for byte the same.
_LEFT_OUT = Field(exclude_if=lambda v: v is None)


def _words(text: str) -> list[str]:
    """The words of a sentence, lower case, without punctuation."""
    return sorted(re.findall(r"[\wäöüÄÖÜß-]+", text.lower()))


class Example(_Strict):
    """Where a verb or phrase is used: a line of the topic's dialogue (the
    app shows it in the word's plate), and its English for the help
    levels."""

    de: _Text
    en: _Text


class Word(_Strict):
    """A key word: as it's written (a noun without its article), its
    article if it's a noun, what it means, its drawing, and for a verb or a
    phrase the line of the dialogue that uses it."""

    id: ClipId | None = None
    de: Annotated[str, Field(min_length=1, max_length=60)]
    article: Article | None = None
    pos: Pos
    plural: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    en: _Short
    drawing: DrawingId | None = None
    example: Example | None = None

    @property
    def full(self) -> str:
        """With its article, as it is read out: "die Kasse"."""
        return f"{self.article} {self.de}" if self.article else self.de

    @model_validator(mode="after")
    def _noun_has_article(self) -> "Word":
        if (self.pos == "noun") != (self.article is not None):
            raise ValueError("a noun has an article, and only a noun")
        if self.plural is not None and self.pos != "noun":
            raise ValueError("only a noun has a plural")
        if self.example is not None and self.pos == "noun":
            raise ValueError("a noun shows its plural, not an example")
        return self


class WordsStep(_Strict):
    kind: Literal["words"] = "words"
    words: Annotated[list[Word], Field(min_length=5, max_length=10)]

    @model_validator(mode="after")
    def _different(self) -> "WordsStep":
        if len({w.de for w in self.words}) != len(self.words):
            raise ValueError("every word once")
        return self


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

    id: ClipId | None = None
    who: Literal["partner", "learner"]
    de: _Text | None = None
    en: _Text | None = None
    choices: Annotated[list[Choice], Field(min_length=3, max_length=3)] | None = None

    @property
    def said(self) -> str:
        """What is said here: the line, or the right reply at a choice (what
        its recording says)."""
        return self.de if self.de is not None else self.choices[0].de

    @property
    def said_en(self) -> str:
        return self.en if self.en is not None else self.choices[0].en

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
    lines: Annotated[list[Line], Field(min_length=3, max_length=16)]

    @model_validator(mode="after")
    def _choices(self) -> "DialogueStep":
        if not 1 <= self.choice_points <= 5:
            raise ValueError("a dialogue asks for the learner's reply 1 to 5 times")
        if self.lines[0].who != "partner":
            raise ValueError("the partner speaks first")
        return self

    @property
    def choice_points(self) -> int:
        return sum(1 for line in self.lines if line.choices is not None)

    def says(self, text: str) -> bool:
        """Whether `text` is said in it: in one of its lines, or in the right
        reply at a choice (a word's example is the sentence that uses it)."""
        return any(text in (line.de or "") or (line.choices and text in line.choices[0].de)
                   for line in self.lines)


_Reason = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^→⇒➔]+$")]


class ShownWord(_Strict):
    """A word a sign is about: its place in the finished sentence (from 0,
    split at every space), itself with what lights in [brackets], and what
    its sign needs (an article's colour, a place's tag)."""

    at: Annotated[int, Field(ge=0, le=40)]
    word: Annotated[str, Field(min_length=1, max_length=40)]
    article: Annotated[Article | None, _LEFT_OUT] = None
    tag: Annotated[Annotated[str, Field(min_length=1, max_length=6)] | None, _LEFT_OUT] = None


class Show(_Strict):
    """What a grammar rule does in the finished sentence, and why: shown
    after the answer (the catalog's signs, `grammar.scene`)."""

    sign: Literal["light", "article", "link", "bracket", "place"]
    words: Annotated[list[ShownWord], Field(min_length=1, max_length=6)]
    de: _Reason
    en: _Reason


def _fits(step: "GapStep | BuildStep | ChoiceStep") -> None:
    """A sign fits the finished sentence of its exercise (the catalog's own
    check: one implementation)."""
    if step.show is None:
        return
    show = step.show.model_dump(mode="json")
    for path, detail in sign_findings(show, finished(step.kind, step.model_dump(mode="json"))):
        raise ValueError(f"show.{path}: {detail}")


class GapStep(_Strict):
    """A sentence with one gap; three words for it, the right one first;
    what the sentence means (for the help levels) and, at B1 and above, a
    short note on why."""

    kind: Literal["gap"] = "gap"
    sentence: _Text
    options: Annotated[list[_Short], Field(min_length=3, max_length=3)]
    en: _Text | None = None
    note: _Text | None = None
    skill: Skill | None = None

    show: Annotated[Show | None, _LEFT_OUT] = None

    @model_validator(mode="after")
    def _one_gap(self) -> "GapStep":
        if self.sentence.count(SLOT) != 1:
            raise ValueError("a gap sentence has one gap")
        if len(set(self.options)) != len(self.options):
            raise ValueError("three different words")
        _fits(self)
        return self


class BuildStep(_Strict):
    """A sentence with slots; its tiles in the right order."""

    kind: Literal["build"] = "build"
    sentence: _Text
    tiles: Annotated[list[_Short], Field(min_length=2, max_length=6)]
    en: _Text | None = None
    note: _Text | None = None
    skill: Skill | None = None

    show: Annotated[Show | None, _LEFT_OUT] = None

    @model_validator(mode="after")
    def _a_tile_per_slot(self) -> "BuildStep":
        if self.sentence.count(SLOT) != len(self.tiles):
            raise ValueError("one tile per slot")
        if len(set(self.tiles)) != len(self.tiles):
            raise ValueError("different tiles")
        _fits(self)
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
    drawing: DrawingId | None = None


class MatchStep(_Strict):
    """Words and what they mean, to put together. With `pictures` (A0) the
    meanings are the words' drawings; `en` stays for older apps."""

    kind: Literal["match"] = "match"
    pairs: Annotated[list[Pair], Field(min_length=3, max_length=5)]
    pictures: bool = False

    @model_validator(mode="after")
    def _different(self) -> "MatchStep":
        if len({p.de for p in self.pairs}) != len(self.pairs) or len(
            {p.en for p in self.pairs}
        ) != len(self.pairs):
            raise ValueError("every word and every meaning once")
        if self.pictures and (any(p.drawing is None for p in self.pairs)
                              or len({p.drawing for p in self.pairs}) != len(self.pairs)):
            raise ValueError("a picture match has a different drawing for every pair")
        return self


# ---- The course's stations (A0–A2, 2026-12-17; B1, 2027) ---------------------------------

class ListenStep(_Strict):
    """Hören: the topic's dialogue as a scene, heard line by line (the right
    reply at every choice). It has no content of its own: it is the
    dialogue's, in the recorded voice."""

    kind: Literal["listen"] = "listen"


class HearPickStep(_Strict):
    """Was hörst du? A line of the dialogue plays (`line`, its id); its text
    among three, the right one first."""

    kind: Literal["hear_pick"] = "hear_pick"
    line: ClipId
    options: Annotated[list[_Text], Field(min_length=3, max_length=3)]
    en: _Text | None = None

    @model_validator(mode="after")
    def _different(self) -> "HearPickStep":
        if len(set(self.options)) != 3:
            raise ValueError("three different texts")
        return self


class HearBuildStep(_Strict):
    """Hör und bau: a line of the dialogue plays; the learner builds it. As
    a build: a sentence with slots and its tiles in the right order; filled
    in, it is the line."""

    kind: Literal["hear_build"] = "hear_build"
    line: ClipId
    sentence: _Text
    tiles: Annotated[list[_Short], Field(min_length=2, max_length=6)]
    en: _Text | None = None

    @model_validator(mode="after")
    def _a_tile_per_slot(self) -> "HearBuildStep":
        if self.sentence.count(SLOT) != len(self.tiles):
            raise ValueError("one tile per slot")
        if len(set(self.tiles)) != len(self.tiles):
            raise ValueError("different tiles")
        return self

    @property
    def built(self) -> str:
        """The sentence with its tiles in their slots."""
        out = self.sentence
        for tile in self.tiles:
            out = out.replace(SLOT, tile, 1)
        return out


class HearWordStep(_Strict):
    """Welches Wort? (A0) A word plays (`word`, its id); its drawing among
    three words' drawings (`options`, word ids, the right one first)."""

    kind: Literal["hear_word"] = "hear_word"
    word: ClipId
    options: Annotated[list[ClipId], Field(min_length=3, max_length=3)]

    @model_validator(mode="after")
    def _right_first(self) -> "HearWordStep":
        if self.options[0] != self.word or len(set(self.options)) != 3:
            raise ValueError("three different words, the one heard first")
        return self


class GrammarStep(_Strict):
    """Grammatik: the grammar card that fits the unit, by its pattern in
    the brain's catalog (one that counts from A0, A1, A2 or B1). The card itself is
    content of its own (the set `grammar`)."""

    kind: Literal["grammar"] = "grammar"
    pattern: Annotated[str, Field(pattern=r"^[a-z_]+\.[a-z0-9_]+$")]

    @model_validator(mode="after")
    def _a_card_there_is(self) -> "GrammarStep":
        from app.brain.catalog import CATALOG

        found = CATALOG.get(self.pattern)
        if found is None or found.min_level not in CARD_LEVELS:
            raise ValueError(f"{self.pattern}: not a pattern with a card (A0, A1, A2 or B1)")
        return self


class BothForms(_Strict):
    """A German text in the form a masculine and a feminine tutor says it
    ("ich bin der Kellner", "ich bin die Kellnerin")."""

    m: _Text
    f: _Text


class Role(_Strict):
    """Who the tutor plays: the noun alone, for "Emma als Kellnerin"."""

    m: _Short
    f: _Short
    en: _Short


class Phrase(_Strict):
    de: _Short
    en: _Short


class Mission(_Strict):
    """A unit's Sprechzeit: who the tutor plays, the situation (as the
    learner reads it), three things the learner should manage to say, and
    the one sentence the tutor sets the scene with."""

    role: Role
    situation: Example
    phrases: Annotated[list[Phrase], Field(min_length=3, max_length=3)]
    opening: BothForms

    @model_validator(mode="after")
    def _different(self) -> "Mission":
        if len({p.de for p in self.phrases}) != 3:
            raise ValueError("three different phrases")
        return self


class Course(_Strict):
    """A topic as a unit of the course: its place in its level (1 is the
    first), and its mission."""

    unit: Annotated[int, Field(ge=1, le=20)]
    mission: Mission


# ---- "Gespräch vorbereiten" (B1–C2) ---------------------------------------------------

class Question(_Strict):
    """A question on the text; three answers, the right one first."""

    question: _Text
    options: Annotated[list[_Text], Field(min_length=3, max_length=3)]

    @model_validator(mode="after")
    def _different(self) -> "Question":
        if len(set(self.options)) != 3:
            raise ValueError("three different answers")
        return self


class ReadingStep(_Strict):
    """Lesen: a short text (paragraphs split by a blank line) and two or
    three questions on it."""

    kind: Literal["reading"] = "reading"
    title: _Short
    text: Annotated[str, Field(min_length=200, max_length=2600)]
    questions: Annotated[list[Question], Field(min_length=2, max_length=3)]

    @property
    def word_count(self) -> int:
        return len(self.text.split())


class Expression(_Strict):
    """A key expression (a collocation, a phrase): as the notebook keeps
    it, what it means, and a sentence that uses it."""

    de: Annotated[str, Field(min_length=1, max_length=60)]
    en: _Short
    example: _Text


class ExpressionsStep(_Strict):
    kind: Literal["expressions"] = "expressions"
    items: Annotated[list[Expression], Field(min_length=5, max_length=9)]

    @model_validator(mode="after")
    def _different(self) -> "ExpressionsStep":
        if len({e.de for e in self.items}) != len(self.items):
            raise ValueError("every expression once")
        return self


class ChoiceStep(_Strict):
    """The right sentence of three: the formal one, the fitting opinion
    phrase, the near-synonym, the idiom, the style. `sentence` is what the
    prompt is about, if anything; `note` says why, after the answer."""

    kind: Literal["choice"] = "choice"
    prompt: _Text
    sentence: _Text | None = None
    options: Annotated[list[_Text], Field(min_length=3, max_length=3)]
    note: _Text | None = None
    en: _Text | None = None
    skill: Skill | None = None
    show: Annotated[Show | None, _LEFT_OUT] = None

    @model_validator(mode="after")
    def _different(self) -> "ChoiceStep":
        if len(set(self.options)) != 3:
            raise ValueError("three different options")
        _fits(self)
        return self


class ArguePoint(_Strict):
    """One point: as a sentence of its own, and as it goes on after a
    connector that starts the sentence (verb second, no capital)."""

    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9]{0,7}$")]
    de: _Text
    after: _Text

    @model_validator(mode="after")
    def _same_words(self) -> "ArguePoint":
        if _words(self.de) != _words(self.after):
            raise ValueError(f"{self.id}: 'after' has the same words as 'de'")
        if not self.after[0].islower() or self.after[-1] not in ".!":
            raise ValueError(f"{self.id}: 'after' goes on a sentence and ends it")
        return self


class ArgueSide(_Strict):
    """One view: its three points, the one that follows from the others
    (it comes last), and the connectors that start its three sentences."""

    view: _Short
    points: Annotated[list[str], Field(min_length=3, max_length=3)]
    conclusion: str
    connectors: Annotated[list[_Short], Field(min_length=3, max_length=3)]

    @model_validator(mode="after")
    def _conclusion_is_its_own(self) -> "ArgueSide":
        if self.conclusion not in self.points:
            raise ValueError("the conclusion is one of the side's points")
        return self


class ArgueStep(_Strict):
    """Argumente: six points on `question`, three for each view. The
    learner picks the first view's three, orders them into a statement
    with its connectors, then orders the other view's into theirs."""

    kind: Literal["argue"] = "argue"
    question: _Text
    points: Annotated[list[ArguePoint], Field(min_length=6, max_length=6)]
    sides: Annotated[list[ArgueSide], Field(min_length=2, max_length=2)]

    @model_validator(mode="after")
    def _two_fair_sides(self) -> "ArgueStep":
        ids = [p.id for p in self.points]
        if len(set(ids)) != 6:
            raise ValueError("six different points")
        mine = [i for side in self.sides for i in side.points]
        if sorted(mine) != sorted(ids):
            raise ValueError("each point belongs to exactly one side")
        if self.sides[0].view == self.sides[1].view:
            raise ValueError("two different views")
        return self

    # The first side's three points picked, and each side's statement.
    QUESTIONS: ClassVar[int] = 5


Step = Annotated[
    WordsStep | DialogueStep | GapStep | BuildStep | ArticleStep | MatchStep
    | ReadingStep | ExpressionsStep | ChoiceStep | ArgueStep
    | ListenStep | HearPickStep | HearBuildStep | HearWordStep | GrammarStep,
    Field(discriminator="kind"),
]

TRAINING_EXERCISES = frozenset({"gap", "build", "article", "match"})
PREPARE_EXERCISES = frozenset({"gap", "build", "choice"})
# The listening exercises, among a unit's others.
LISTENING_EXERCISES = frozenset({"hear_pick", "hear_build", "hear_word"})

# The kinds every app can show (those from before the course, which drop a
# whole topic over a kind they don't know): what the sets `topics` and
# `topics.v2` hold. The course's kinds go out with `topics.v3` alone.
CLASSIC_KINDS = frozenset({"words", "dialogue", "gap", "build", "article", "match",
                           "reading", "expressions", "choice", "argue"})
COURSE_KINDS = frozenset({"listen", "grammar"}) | LISTENING_EXERCISES


def questions_in(step) -> int:
    """How many answers of the learner's a step scores: each reply picked,
    each gap, sentence, article and choice, each pair, each question on the
    text, the arguments' five. The words and expressions are only met."""
    match step:
        case WordsStep() | ExpressionsStep() | ListenStep() | GrammarStep():
            # Met, heard to the end, or a card with exercises of its own.
            return 0
        case DialogueStep():
            return step.choice_points
        case MatchStep():
            return len(step.pairs)
        case ReadingStep():
            return len(step.questions)
        case ArgueStep():
            return ArgueStep.QUESTIONS
        case _:
            return 1


def format_of(kinds: list[str]) -> Format:
    """A topic's format, from its steps: a text to read first is the
    preparation for a conversation."""
    return "prepare" if kinds and kinds[0] == "reading" else "training"


class TopicContent(_Strict):
    """One topic as authored (content/topics/) and stored (`topics` +
    `topic_steps`; the format is its steps')."""

    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]
    level: CefrLevel
    format: Format = "training"
    title_de: _Short
    title_en: _Short
    blurb_de: Annotated[str, Field(min_length=1, max_length=120)]
    blurb_en: Annotated[str, Field(min_length=1, max_length=120)]
    drawing: DrawingId
    minutes: Annotated[int, Field(ge=1, le=30)]
    # As a unit of the course (A0–B1); None: a topic outside it.
    course: Course | None = None
    steps: Annotated[list[Step], Field(min_length=4, max_length=16)]

    @model_validator(mode="after")
    def _its_format(self) -> "TopicContent":
        kinds = [s.kind for s in self.steps]
        if format_of(kinds) != self.format:
            raise ValueError(f"a {self.format} topic's steps are of the other format")
        if self.format == "training":
            # words, [listen], dialogue, exercises, [grammar]
            rest = kinds[1:]
            if rest[:1] == ["listen"]:
                rest = rest[1:]
            if kinds[:1] != ["words"] or rest[:1] != ["dialogue"]:
                raise ValueError("a training starts with its words, then its dialogue "
                                 "(heard first, as a unit)")
            exercises = rest[1:-1] if rest[-1:] == ["grammar"] else rest[1:]
            if not exercises or not set(exercises) <= (TRAINING_EXERCISES
                                                        | LISTENING_EXERCISES):
                raise ValueError("after the dialogue: exercises only, then at most "
                                 "the grammar card")
        else:
            if kinds[:2] != ["reading", "expressions"] or kinds[-1] != "argue":
                raise ValueError("a preparation: reading, expressions, exercises, "
                                 "then the arguments")
            middle = kinds[2:-1]
            if not middle or not set(middle) <= PREPARE_EXERCISES:
                raise ValueError("between the expressions and the arguments: "
                                 "exercises only")
            if self.course is not None:
                raise ValueError("only a training is a unit of the course")
        return self

    @model_validator(mode="after")
    def _its_ids(self) -> "TopicContent":
        """Ids are a topic's own: each word's and each line's once; what a
        listening exercise names is there, and says what the exercise
        shows. A unit of the course has them all."""
        words = {w.id: w for w in self.words if w.id is not None}
        lines = {line.id: line for line in self.lines if line.id is not None}
        if len(words) != sum(w.id is not None for w in self.words):
            raise ValueError("every word id once")
        if len(lines) != sum(line.id is not None for line in self.lines):
            raise ValueError("every line id once")
        if self.course is not None and (len(words) != len(self.words)
                                        or len(lines) != len(self.lines)):
            raise ValueError("a unit's words and lines all have their ids")
        for step in self.steps:
            match step:
                case HearPickStep():
                    line = lines.get(step.line)
                    if line is None or step.options[0] != line.said:
                        raise ValueError(f"hear_pick {step.line}: its first text is "
                                         "the line's")
                case HearBuildStep():
                    line = lines.get(step.line)
                    if line is None or step.built != line.said:
                        raise ValueError(f"hear_build {step.line}: built, it is the line")
                case HearWordStep():
                    heard = [words.get(i) for i in step.options]
                    if any(w is None or w.drawing is None for w in heard) or len(
                            {w.drawing for w in heard}) != 3:
                        raise ValueError(f"hear_word {step.word}: three of the topic's "
                                         "words, each with its own drawing")
                case ListenStep():
                    if len(lines) != len(self.lines):
                        raise ValueError("a dialogue to listen to has an id on "
                                         "every line")
        return self

    @property
    def questions(self) -> int:
        return sum(questions_in(s) for s in self.steps)

    @property
    def classic_steps(self) -> list:
        """Its steps of the kinds every app can show."""
        return [s for s in self.steps if s.kind in CLASSIC_KINDS]

    @property
    def classic_questions(self) -> int:
        """What a go scores in an app that shows the classic kinds alone."""
        return sum(questions_in(s) for s in self.classic_steps)

    @property
    def words(self) -> list[Word]:
        return [w for s in self.steps if isinstance(s, WordsStep) for w in s.words]

    @property
    def lines(self) -> list[Line]:
        """Its dialogue's lines."""
        return [line for s in self.steps if isinstance(s, DialogueStep) for line in s.lines]

    @property
    def partner_name(self) -> str | None:
        """The dialogue's partner, when they are a person with a name of their
        own ("Lena"): the same in German and English. None: a role."""
        step = next((s for s in self.steps if isinstance(s, DialogueStep)), None)
        return step.partner.de if step and step.partner.de == step.partner.en else None

    @property
    def grammar(self) -> str | None:
        """The pattern of its grammar card; None: no card fits it."""
        return next((s.pattern for s in self.steps if isinstance(s, GrammarStep)), None)

    @property
    def expressions(self) -> list[Expression]:
        return [e for s in self.steps if isinstance(s, ExpressionsStep) for e in s.items]

    @property
    def keepable(self) -> list[Word]:
        """What goes into the learner's notebook with the topic (and what
        "Merken" could keep): the words, and the expressions as phrases with
        their meaning."""
        return [*self.words, *(Word(de=e.de, pos="phrase", en=e.en)
                               for e in self.expressions)]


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
    format: Format
    title_de: str
    title_en: str
    blurb_de: str
    blurb_en: str
    drawing: str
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
    saved: list[str]  # its words and expressions the learner has kept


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


class StationIn(BaseModel):
    """A station of a topic is done (app/topics/stations.py). `at`: when,
    by the phone (never taken as later than now; absent: now)."""

    model_config = ConfigDict(extra="forbid")

    station: Annotated[str, Field(pattern=r"^[a-z_]{1,20}$")]
    at: datetime | None = None


class StationOut(BaseModel):
    station: str
    first_done_at: datetime
    done_at: datetime  # the last time
    times: int
