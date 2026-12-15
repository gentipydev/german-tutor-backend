"""How a finished topic changes a learner's results. Pure: no I/O."""

from dataclasses import dataclass
from datetime import datetime

from app.topics.schemas import Progress


@dataclass(frozen=True)
class Folded:
    progress: Progress
    improved: bool  # better than their best before
    first: bool


def better(correct: int, total: int, than_correct: int, than_total: int) -> bool:
    """A larger share right, compared exactly (no rounding)."""
    return correct * than_total > than_correct * total


def fold(old: Progress | None, correct: int, total: int, at: datetime) -> Folded:
    """Their results after finishing once more with `correct` of `total`: the
    best stays unless this is better, the last is this, one more time done."""
    if old is None:
        return Folded(
            Progress(best_correct=correct, best_total=total, last_correct=correct,
                     last_total=total, times_done=1, first_done_at=at, last_done_at=at),
            improved=False, first=True,
        )
    up = better(correct, total, old.best_correct, old.best_total)
    return Folded(
        Progress(
            best_correct=correct if up else old.best_correct,
            best_total=total if up else old.best_total,
            last_correct=correct, last_total=total,
            times_done=old.times_done + 1,
            first_done_at=old.first_done_at, last_done_at=at,
        ),
        improved=up, first=False,
    )
