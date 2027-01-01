"""When a pattern counts as mastered in speaking, and when it is looked at
again. Pure: no I/O.

A pattern's row (`learner_mistakes`) keeps two counts that never touch each
other:

- **The old count** (`status`, `clean_sessions`, `correct_uses`), as it always
  was: three conversations in a row without a slip. It counts only what the
  analyzer is asked for the tutor's own short list. Whoever has no course above A2
  goes by it, an app from before 2026-12-21, and the tutor's list in the prompt.
- **The evidence** (`clean_uses` and the columns after it), where the rules are
  learnt: at A0 to A2, and at B1 with the course (app/core/course.py). It comes
  from every pattern of the learner's: `OVER_DAYS`. Since the
  last slip, six correct uses on three different days, a week or more from the
  first to the last. Three good sentences in one evening say that a rule is
  fresh, not that it stays. A pattern that is mastered is looked at again after
  four weeks, and then after twice as long each time it holds (at most half a
  year): until then nothing asks for it.

What was mastered by the old count while no evidence was kept keeps its mark until
it slips (`old_mark`): before December 2026, and above A2 since the learner came to
their level. So nobody at B1 loses anything when the course comes there.

This is speaking alone. Whether a rule is also practised is kept apart from
it (the phone's `rule:` cards, app/course_state), and what the learner sees as
mastered needs both (app/notebook/rules.py)."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol

from app.core.config import Settings
from app.core.course import BEGINNERS, learns_rules
from app.learners.schemas import Learner

LONGEST = timedelta(days=180)  # between two looks at a mastered pattern


@dataclass(frozen=True)
class MasteryRule:
    uses: int  # correct uses since the last slip
    days: int  # the different days they were on
    span: int  # days from the first of them to the last
    again: timedelta  # mastered: the first look after this long
    # Above A2, where the course is newer than some learners: when this one came to
    # their level. Since then no evidence was kept before the course.
    came: datetime | None = None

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


def rule_for(settings: Settings, learner: Learner) -> MasteryRule | None:
    """The evidence it takes for this learner; None: the old count alone."""
    if not learns_rules(settings, learner):
        return None
    if learner.level in BEGINNERS:
        return OVER_DAYS
    return replace(OVER_DAYS, came=learner.edited_at.get("level"))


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


def _before(at: datetime | None, came: datetime | None) -> bool:
    """Whether nothing was kept there, or nothing since `came` (`MasteryRule.came`)."""
    return at is None or (came is not None and at < came)


def _no_evidence(p: Kept, came: datetime | None = None) -> bool:
    """A row on which no evidence was kept: it stands as the old count has it."""
    return _before(p.slipped_at, came) and _before(p.last_clean_at, came)


def old_mark(p: Kept, came: datetime | None = None) -> bool:
    """Mastered by the old count, while no evidence was kept."""
    return p.status == "resolved" and _no_evidence(p, came) and _before(p.resolved_at, came)


def mastered(p: Kept, came: datetime | None = None) -> bool:
    """In speaking: by the evidence, or by the old count while none was kept."""
    return (p.resolved_at is not None and _still(p)) or old_mark(p, came)


def standing(p: Kept, came: datetime | None = None) -> str:
    """Its status by the evidence: active, improving or resolved."""
    if mastered(p, came):
        return "resolved"
    if holds(p):
        return "improving"
    return p.status if _no_evidence(p, came) else "active"
