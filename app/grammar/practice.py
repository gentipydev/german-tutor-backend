"""What a learner has practised of a grammar rule, as their phone keeps it:
one small card for each rule among the cards of the course's state
(`rule:<pattern>`, app/course_state), a few numbers and never a row for each
answer. Pure: no I/O.

The phone counts it, wherever the rule was met (its card's rounds, a unit's
exercises, the review), and the backend only reads it: practice is half of
mastering a rule where the rules are learnt, speaking the other (app/brain/mastery.py,
app/notebook/rules.py). It is the phone's word, so it is read leniently:
anything unreadable is nothing practised."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from app.brain.catalog import KEY_RE

CARD = "rule:"

# Enough practice: so many right answers, on so many different days, of the last
# LATELY at most one wrong, and the rule written by the learner themselves, not
# only picked and built. The phone asks a rule in four ways, each once the one
# before went well (0 to pick, 1 to build, 2 to write, 3 to say aloud): at the
# last, writing it has gone well. Three short sittings a few days apart.
ENOUGH_RIGHT = 8
ENOUGH_DAYS = 3
LATELY = 5
WRITTEN = 3


@dataclass(frozen=True)
class RulePractice:
    right: int = 0  # answers at the first try
    wrong: int = 0
    days: int = 0  # on how many different days one was right
    lately: str = ""  # the last ten, the newest at the end: "1101"
    stage: int = 0  # how the phone asks it now

    @classmethod
    def of(cls, state: Any) -> "RulePractice":
        """From a card's state (`{"p": {"r", "w", "d", "on", "l", "s", "m"}, …}`)."""
        kept = state.get("p") if isinstance(state, Mapping) else None
        if not isinstance(kept, Mapping):
            return cls()

        def count(key: str) -> int:
            n = kept.get(key)
            return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0

        lately = kept.get("l")
        return cls(count("r"), count("w"), count("d"),
                   lately if isinstance(lately, str) and set(lately) <= {"0", "1"} else "",
                   count("s"))

    @property
    def enough(self) -> bool:
        """Whether practice has shown enough of the rule, and still does."""
        return (self.right >= ENOUGH_RIGHT and self.days >= ENOUGH_DAYS
                and len(self.lately) >= LATELY and self.lately[-LATELY:].count("0") <= 1
                and self.stage >= WRITTEN)


NONE = RulePractice()


def rules_of(cards: Iterable[tuple[str, Any]]) -> dict[str, RulePractice]:
    """The rules among a learner's cards (key, state)."""
    return {key.removeprefix(CARD): RulePractice.of(state) for key, state in cards
            if key.startswith(CARD) and KEY_RE.match(key.removeprefix(CARD))}
