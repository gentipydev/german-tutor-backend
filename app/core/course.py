"""Who has Themen as a course, with the grammar that goes with it.

A0 to A2 have had both since December 2026, and every app can show them. A course after A2
(B1, 2027) is new to the apps that are installed: they would show B1's discussions as its
units. So it takes two things.

- **The app says that it can:** `course_b1@1` in `X-Pieces`, and `course_b1` in a call's
  `?can=`. Without it every answer is the one it always was, byte for byte
  (tests/test_app_of_build_16.py).
- **The switch is on:** COURSE_LEVELS names the levels whose learners have the course,
  COURSE_LEVELS_EARLY those that only the accounts in ADMIN_USER_IDS have yet. As long as
  neither names B1, no app gets anything of it.

Content is the same for everyone who asks for it, so no learner is looked up there: an app
that says the word gets B1's units as soon as one of the two names B1, and shows them to
whoever has the course (`course.levels` in GET /v1/bootstrap)."""

from collections.abc import Collection
from uuid import UUID

from app.core.config import Settings
from app.learners.schemas import CefrLevel, Learner

# The levels whose course every app can show.
BEGINNERS = (CefrLevel.A0, CefrLevel.A1, CefrLevel.A2)

# What an app says that knows the course of a level after A2: in `X-Pieces`, beside the
# pieces it draws (app/content/topics.py reads the header), and as it starts a call.
KNOWS = {CefrLevel.B1: "course_b1"}

# The levels after A2 whose course an app gets.
More = frozenset[CefrLevel]
NO_MORE: More = frozenset()


def levels_of(settings: Settings, learner_id: UUID) -> list[CefrLevel]:
    """The levels with a course for this learner, whatever theirs is now."""
    early = settings.course_levels_early if learner_id in settings.admin_user_ids else []
    return list(dict.fromkeys([*settings.course_levels, *early]))


def has_course(settings: Settings, learner: Learner) -> bool:
    return learner.level in levels_of(settings, learner.id)


def learns_rules(settings: Settings, learner: Learner) -> bool:
    """Whether the rules are learnt, practised and brought back at this learner's level: at
    A0 to A2 for everyone, after that with the course."""
    return learner.level in BEGINNERS or has_course(settings, learner)


def more_for(settings: Settings, can: frozenset[tuple[str, int]] | None) -> More:
    """The levels after A2 whose course goes out to an app that says it can show `can`."""
    on = {*settings.course_levels, *settings.course_levels_early}
    return frozenset(level for level, word in KNOWS.items()
                     if can is not None and (word, 1) in can and level in on)


def goes_out(level: CefrLevel | str, more: More) -> bool:
    """Whether something of the course learnt at `level` (a unit, a rule's card, a step of
    the path) is for an app that gets `more`."""
    level = CefrLevel(level)
    return level in BEGINNERS or level in more


def heard_in_a_call(settings: Settings, learner: Learner, can: frozenset[str]) -> frozenset[str]:
    """What an app said that it can do (`?can=`), without the courses this learner doesn't
    have: then their tutor says nothing of them either."""
    theirs = levels_of(settings, learner.id)
    return can - {word for level, word in KNOWS.items() if level not in theirs}


def shows_rules(level: CefrLevel, can: Collection[str]) -> bool:
    """Whether the phone they are talking on has the grammar of `level` (`can`: as
    `heard_in_a_call` leaves it)."""
    return level in BEGINNERS or KNOWS.get(level) in can
