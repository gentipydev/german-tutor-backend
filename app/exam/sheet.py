"""The sheet of an exam: what a learner reaches in one part, by the exam's own
criteria. One shape for all of them, the letter and the talk, so the app has one view
for it. (Its place is app/exam/, where it moves; nothing in here is about letters.)

It is an estimate of ours and says so: "ungefähr B1", never "bestanden"."""

from typing import Literal

from pydantic import BaseModel


class Criterion(BaseModel):
    key: str  # "task", "communication", "fluency", "correctness", "vocabulary", "pronunciation"
    title: str  # as the exam calls it
    points: float | None  # None: not judged yet
    most: float
    said: str | None = None  # one sentence of the learner's own, as said or written
    better: str | None = None


class NextStep(BaseModel):
    """Something to practise now. `key`: a rule's or a topic's id."""

    kind: Literal["grammar", "topic", "review", "call"]
    key: str
    line: str  # German, one line


class ExamSheet(BaseModel):
    exam: str  # "dtz"
    part: str  # "speaking.1", "letter"
    criteria: list[Criterion]
    roughly: str | None  # "ungefähr B1", never "bestanden"
    next_steps: list[NextStep] = []  # at most three


def points_of(sheet: ExamSheet) -> float:
    """The sum of what is judged."""
    return sum(c.points for c in sheet.criteria if c.points is not None)
