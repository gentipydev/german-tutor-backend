"""How long and how hard each level's topics are, and the numbers that show
it: each level clearly harder than the one before (words, sentence length,
dialogue or text length, exercises), and within a level the topics
from easier to harder (tests/test_topics_levels.py holds the content to
it; scripts/topics_report.py prints the table).

B1 has both: its discussions (`LEVEL_SPEC`), and the units of its course
(`UNIT_SPEC`), which go on from A2's."""

import re
from dataclasses import dataclass
from statistics import mean
from typing import get_args

from app.learners.schemas import CefrLevel
from app.topics.schemas import (
    LISTENING_EXERCISES,
    PREPARE_EXERCISES,
    TRAINING_EXERCISES,
    ArgueStep,
    ChoiceStep,
    DialogueStep,
    ExpressionsStep,
    Format,
    ReadingStep,
    Skill,
    TopicContent,
    WordsStep,
)

# What a prepare topic's exercises practise (`skill` on gap, build, choice).
SKILLS = get_args(Skill)


@dataclass(frozen=True)
class LevelSpec:
    level: CefrLevel
    format: Format
    minutes: int
    # A training's words, or a preparation's expressions.
    words: tuple[int, int]
    exercises: tuple[int, int]
    # A training's dialogue.
    lines: tuple[int, int] | None = None
    choice_points: tuple[int, int] | None = None
    # A preparation's text, and the questions on it.
    text_words: tuple[int, int] | None = None
    reading_questions: int | None = None
    # What its exercises practise, at the least (a preparation's).
    skills: frozenset[str] = frozenset()
    # A unit's listening exercises, among the others (the course, A0–B1).
    listening: tuple[int, int] | None = None


LEVEL_SPEC: dict[CefrLevel, LevelSpec] = {
    CefrLevel.A0: LevelSpec(CefrLevel.A0, "training", 2, words=(5, 6), exercises=(3, 3),
                            lines=(3, 4), choice_points=(1, 2), listening=(2, 2)),
    CefrLevel.A1: LevelSpec(CefrLevel.A1, "training", 4, words=(7, 8), exercises=(7, 7),
                            lines=(8, 10), choice_points=(3, 4), listening=(2, 2)),
    CefrLevel.A2: LevelSpec(CefrLevel.A2, "training", 5, words=(9, 10), exercises=(8, 8),
                            lines=(12, 12), choice_points=(4, 4), listening=(3, 3)),
    CefrLevel.B1: LevelSpec(CefrLevel.B1, "prepare", 6, words=(6, 6), exercises=(4, 4),
                            text_words=(100, 140), reading_questions=2,
                            skills=frozenset({"connector", "register", "order"})),
    CefrLevel.B2: LevelSpec(CefrLevel.B2, "prepare", 7, words=(7, 7), exercises=(5, 5),
                            text_words=(150, 200), reading_questions=3,
                            skills=frozenset({"connector", "register", "order",
                                              "synonym", "idiom"})),
    CefrLevel.C1: LevelSpec(CefrLevel.C1, "prepare", 8, words=(8, 8), exercises=(6, 6),
                            text_words=(200, 260), reading_questions=3,
                            skills=frozenset({"connector", "register", "order",
                                              "synonym", "idiom", "style"})),
    CefrLevel.C2: LevelSpec(CefrLevel.C2, "prepare", 9, words=(8, 8), exercises=(7, 7),
                            text_words=(260, 330), reading_questions=3,
                            skills=frozenset({"connector", "register", "order",
                                              "synonym", "idiom", "style"})),
}

# The units of the course after A2, beside that level's preparations: a little more of
# everything than at A2. With `listen` and `grammar` a unit then fills a topic (16 steps).
UNIT_SPEC: dict[CefrLevel, LevelSpec] = {
    CefrLevel.B1: LevelSpec(CefrLevel.B1, "training", 6, words=(10, 10), exercises=(9, 9),
                            lines=(14, 14), choice_points=(5, 5), listening=(3, 3)),
}

LEVELS = list(LEVEL_SPEC)


def spec_of(topic: TopicContent) -> LevelSpec:
    """The numbers a topic is held to."""
    unit = UNIT_SPEC.get(topic.level) if topic.course is not None else None
    return unit or LEVEL_SPEC[topic.level]


def sentences(text: str) -> list[str]:
    """The sentences of a text: split after . ! ? (or after one and a closing
    quote) where a capital, a number or an opening quote follows."""
    parts = re.split(r"(?:(?<=[.!?…])|(?<=[.!?…][“\"]))\s+(?=[\"„A-ZÄÖÜ0-9])", text.strip())
    return [p for p in (part.strip() for part in parts) if p]


def word_count(sentence: str) -> int:
    """Its words: anything with a letter or a digit ("6,20" is one)."""
    return sum(1 for token in sentence.split() if re.search(r"\w", token))


def main_sentences(topic: TopicContent) -> list[str]:
    """What the learner mostly reads: a training's dialogue (every line, the
    right reply at a choice), a preparation's text."""
    out: list[str] = []
    for step in topic.steps:
        if isinstance(step, DialogueStep):
            for line in step.lines:
                said = line.de if line.de else line.choices[0].de
                out += sentences(said)
        elif isinstance(step, ReadingStep):
            out += sentences(step.text.replace("\n", " "))
    return out


@dataclass(frozen=True)
class Metrics:
    id: str
    level: CefrLevel
    format: Format
    minutes: int
    words: int  # words (training) or expressions (preparation)
    length: int  # dialogue lines (training) or the text's words (preparation)
    exercises: int  # of the classic kinds (gap, build, article, match, choice)
    questions: int
    sentence: float  # mean words per sentence of the main text
    long_words: float  # share of its words with 10 letters or more
    skills: frozenset[str]
    listening: int = 0  # a unit's listening exercises

    @property
    def difficulty(self) -> float:
        """One number to order a level's topics by: sentence length, with long
        words weighing in."""
        return round(self.sentence * (1 + self.long_words), 3)


def metrics(topic: TopicContent) -> Metrics:
    main = main_sentences(topic)
    tokens = [t for s in main for t in re.findall(r"[A-Za-zÄÖÜäöüß]+", s)]
    words = sum(len(s.words) for s in topic.steps if isinstance(s, WordsStep)) + sum(
        len(s.items) for s in topic.steps if isinstance(s, ExpressionsStep))
    kinds = [s.kind for s in topic.steps]
    if topic.format == "training":
        length = sum(len(s.lines) for s in topic.steps if isinstance(s, DialogueStep))
        exercises = sum(k in TRAINING_EXERCISES for k in kinds)
    else:
        length = sum(s.word_count for s in topic.steps if isinstance(s, ReadingStep))
        exercises = sum(k in PREPARE_EXERCISES for k in kinds)
    skills = frozenset(s.skill for s in topic.steps
                       if getattr(s, "skill", None) is not None)
    return Metrics(
        id=topic.id, level=topic.level, format=topic.format, minutes=topic.minutes,
        words=words, length=length, exercises=exercises, questions=topic.questions,
        sentence=round(mean(word_count(s) for s in main), 2) if main else 0.0,
        long_words=round(sum(1 for t in tokens if len(t) >= 10) / len(tokens), 3)
        if tokens else 0.0,
        skills=skills,
        listening=sum(k in LISTENING_EXERCISES for k in kinds),
    )


def problems(topic: TopicContent) -> list[str]:
    """Where a topic leaves its level's spec (empty: none)."""
    spec = spec_of(topic)
    m = metrics(topic)
    out = []

    def within(name: str, value: int, bounds: tuple[int, int] | None) -> None:
        if bounds is not None and not bounds[0] <= value <= bounds[1]:
            out.append(f"{name} {value}, not {bounds[0]}–{bounds[1]}")

    if topic.format != spec.format:
        out.append(f"format {topic.format}, not {spec.format}")
    if topic.minutes != spec.minutes:
        out.append(f"minutes {topic.minutes}, not {spec.minutes}")
    within("words" if spec.format == "training" else "expressions", m.words, spec.words)
    within("exercises", m.exercises, spec.exercises)
    within("listening exercises", m.listening, spec.listening)
    if spec.format == "training":
        within("dialogue lines", m.length, spec.lines)
        for step in topic.steps:
            if isinstance(step, DialogueStep):
                within("choice points", step.choice_points, spec.choice_points)
    else:
        within("text words", m.length, spec.text_words)
        for step in topic.steps:
            if isinstance(step, ReadingStep) and len(step.questions) != spec.reading_questions:
                out.append(f"{len(step.questions)} questions on the text, "
                           f"not {spec.reading_questions}")
        if missing := spec.skills - m.skills:
            out.append(f"no exercise for {', '.join(sorted(missing))}")
        if not any(isinstance(s, ArgueStep) for s in topic.steps):
            out.append("no arguments")
        if not any(isinstance(s, ChoiceStep) for s in topic.steps):
            out.append("no choice of sentences")
    return out
