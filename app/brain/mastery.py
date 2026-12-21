"""When a pattern counts as mastered in speaking, and when it is looked at
again. Pure: no I/O.

A pattern's row (`learner_mistakes`) keeps two counts that never touch each
other:

- **The old count** (`status`, `clean_sessions`, `correct_uses`), as it always
  was: three conversations in a row without a slip. It counts only what the
  analyzer is asked for the tutor's own short list. B1 to C2 go by it, an app
  from before 2026-12-21, and the tutor's list in the prompt.
- **The evidence** (`clean_uses` and the columns after it), at A0 to A2
  (`GRAMMAR_LEVELS`), from every pattern of the learner's: `OVER_DAYS`. Since the
  last slip, six correct uses on three different days, a week or more from the
  first to the last. Three good sentences in one evening say that a rule is
  fresh, not that it stays. A pattern that is mastered is looked at again after
  four weeks, and then after twice as long each time it holds (at most half a
  year): until then nothing asks for it.

What was mastered by the old count before evidence was kept keeps its mark until
it slips.

This is speaking alone. Whether a rule is also practised is kept apart from
it (the phone's `rule:` cards, app/course_state), and what the learner sees as
mastered needs both (app/notebook/rules.py)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from app.learners.schemas import CefrLevel

# The levels with grammar cards: whose rules are learnt, practised and brought
# back. Everything above keeps to what it was.
GRAMMAR_LEVELS = frozenset({CefrLevel.A0, CefrLevel.A1, CefrLevel.A2})

LONGEST = timedelta(days=180)  # between two looks at a mastered pattern


@dataclass(frozen=True)
class MasteryRule:
    uses: int  # correct uses since the last slip
    days: int  # the different days they were on
    span: int  # days from the first of them to the last
    again: timedelta  # mastered: the first look after this long

    def met(self, uses: int, days: int, since: datetime | None,
            last: datetime | None) -> bool:
        if since is None or last is None:
            return False
        return (uses >= self.uses and days >= self.days
                and (last.date() - since.date()).days >= self.span)

    def look_again(self, now: datetime, since: datetime | None) -> datetime:
        """When a pattern that holds `now` is looked at next: after twice as
        long as it has held (`since`; None: only from now on)."""
        held = now - since if since is not None else timedelta(0)
        return now + min(max(self.again, 2 * held), LONGEST)


OVER_DAYS = MasteryRule(uses=6, days=3, span=7, again=timedelta(days=28))


def rule_for(level: CefrLevel) -> MasteryRule | None:
    """The evidence it takes at `level`; None: the old count alone."""
    return OVER_DAYS if level in GRAMMAR_LEVELS else None


# ---- Reading a row -----------------------------------------------------------------------

class Kept(Protocol):
    """A pattern's row, however it is held."""

    status: str
    occurrences: int
    slipped_at: datetime | None
    last_clean_at: datetime | None
    clean_after: int | None
    resolved_at: datetime | None


def _still(p: Kept) -> bool:
    """Whether no slip has come since the evidence began. It is told by the
    number of slips: a server from before counts one without knowing of the
    evidence."""
    return p.clean_after is not None and p.clean_after == p.occurrences


def holds(p: Kept) -> bool:
    """Whether there is evidence since the last slip."""
    return p.last_clean_at is not None and _still(p)


def _before(p: Kept) -> bool:
    """A row on which no evidence was ever kept."""
    return p.slipped_at is None and p.last_clean_at is None


def mastered(p: Kept) -> bool:
    """In speaking: by the evidence, or by the old count before any was kept."""
    if p.resolved_at is not None:
        return _still(p)
    return p.status == "resolved" and _before(p)


def standing(p: Kept) -> str:
    """Its status by the evidence: active, improving or resolved."""
    if mastered(p):
        return "resolved"
    if holds(p):
        return "improving"
    return p.status if _before(p) else "active"
