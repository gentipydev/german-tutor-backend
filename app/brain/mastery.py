"""When a pattern counts as mastered in speaking, and when it is looked at
again. Pure: no I/O.

A0 to A2 (`GRAMMAR_LEVELS`, since 2026-12-21): `OVER_DAYS`. Since the last
slip, at least three conversations without one, six correct uses in them, on
three different days, a week or more from the first to the last. Three good
sentences in one evening say that a rule is fresh, not that it stays. A
pattern that is mastered is looked at again after four weeks, and then after
twice as long each time it holds (at most half a year): until then nothing
asks for it.

B1 to C2: `THREE_TALKS`, as it always was: three conversations in a row
without a slip, and that is that.

This is speaking alone. Whether a rule is also practised is kept apart from
it (the phone's `rule:` cards, app/course_state), and what the learner sees as
mastered needs both (app/notebook/rules.py)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.learners.schemas import CefrLevel

# The levels with grammar cards: whose rules are learnt, practised and brought
# back. Everything above keeps to what it was.
GRAMMAR_LEVELS = frozenset({CefrLevel.A0, CefrLevel.A1, CefrLevel.A2})

LONGEST = timedelta(days=180)  # between two looks at a mastered pattern


@dataclass(frozen=True)
class MasteryRule:
    talks: int  # conversations without a slip, since the last one
    uses: int = 0  # correct uses in them
    days: int = 1  # the different days they were on
    span: timedelta = timedelta(0)  # from the first of them to the last
    again: timedelta | None = None  # mastered: the first look after this long

    def met(self, talks: int, uses: int, days: int, since: datetime | None,
            last: datetime | None) -> bool:
        apart = last - since if since is not None and last is not None else timedelta(0)
        return (talks >= self.talks and uses >= self.uses and days >= self.days
                and apart >= self.span)

    def look_again(self, now: datetime, mastered: datetime | None) -> datetime | None:
        """When a pattern that holds `now` is looked at next: `mastered` is
        when it was first (None: now, or before that was kept)."""
        if self.again is None:
            return None
        held = now - mastered if mastered is not None else timedelta(0)
        return now + min(max(self.again, 2 * held), LONGEST)


THREE_TALKS = MasteryRule(talks=3)
OVER_DAYS = MasteryRule(talks=3, uses=6, days=3, span=timedelta(days=7),
                        again=timedelta(days=28))


def rule_for(level: CefrLevel) -> MasteryRule:
    return OVER_DAYS if level in GRAMMAR_LEVELS else THREE_TALKS
