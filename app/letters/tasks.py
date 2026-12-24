"""The tasks of the exam letter (content/letters/dtz.json), all written by us: two to
choose from, as in the exam, each with a situation and four points to write about."""

import json
from collections import Counter
from collections.abc import Collection, Iterable
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

FILE = Path(__file__).resolve().parents[2] / "content" / "letters" / "dtz.json"

MINUTES = 30
POINTS = 4


class LetterTask(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,30}$")]
    set: Annotated[int, Field(ge=1)]  # the two of a set are offered together
    to: str  # as it stands after "An": "Herrn Nowak", "den Kundenservice"
    situation: str
    write: str  # "Schreiben Sie ihr eine E-Mail."
    points: Annotated[tuple[str, ...], Field(min_length=POINTS, max_length=POINTS)]


class TaskFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exam: str
    tasks: list[LetterTask]


@lru_cache
def tasks() -> tuple[LetterTask, ...]:
    return tuple(TaskFile.model_validate(json.loads(FILE.read_text(encoding="utf-8"))).tasks)


def task_of(task_id: str) -> LetterTask | None:
    return next((t for t in tasks() if t.id == task_id), None)


def offered(written: Iterable[str], among: Collection[LetterTask] | None = None
            ) -> list[LetterTask]:
    """The two tasks to choose from now, `written` being those of the learner's letters:
    the first set they have written least from. So a new one each time, and after all of
    them the other task of each."""
    among = tasks() if among is None else among
    times = Counter(written)
    sets = {t.set: 0 for t in among}
    for t in among:
        sets[t.set] += times[t.id]
    chosen = min(sets, key=lambda n: (sets[n], n))
    return [t for t in among if t.set == chosen]
