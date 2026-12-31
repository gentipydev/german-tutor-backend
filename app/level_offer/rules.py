"""When another level is suggested to a learner. Rules decide, never a model: the review
of each talk only says how the learner spoke in it (`SPOKE_AT`). And nothing here changes
a level: the app asks, and the learner answers."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.learners.schemas import CefrLevel, Learner, LevelOffer, LevelSource, LevelStep
from app.sessions.allowance import zone_of

# Which talks count (app/level_offer/talks.py): those with so many turns of the learner's,
# not longer ago than this.
MIN_TURNS = 6
REMEMBERED = timedelta(weeks=6)
# So many of them in a row all above their level, or all below it, on so many days.
IN_A_ROW = 3
DAYS = 2
# So long after a step up they took, so many below it are enough for the way back.
TRYING = timedelta(weeks=4)
BACK_AFTER = 2
# After a no the same step isn't suggested for so long, nor before so many new talks as
# it takes anyway; and after so many never, until they have another level.
AGAIN_AFTER = timedelta(days=30)
NOES = 2

LEVELS = [level for level in CefrLevel if level != CefrLevel.C2]  # the app has no C2


@dataclass(frozen=True)
class Heard:
    """A talk that counts: when it began, and the level the learner spoke at."""

    at: datetime
    level: CefrLevel


def offer_for(learner: Learner, heard: Sequence[Heard], now: datetime) -> LevelOffer | None:
    """The level to suggest to them now. `heard`: their last talks that count, held at
    the level they have; the newest first."""
    found = _way_back(learner, heard, now) or _in_a_row(learner, heard)
    if found is None or learner.level not in LEVELS:
        return None
    kind, to = found
    noes = learner.noes(kind)
    if noes and (len(noes) >= NOES or now - max(noes) < AGAIN_AFTER
                 or sum(talk.at > max(noes) for talk in heard) < IN_A_ROW):
        return None
    return learner.offered(kind, to)


def _way_back(learner: Learner, heard: Sequence[Heard],
              now: datetime) -> tuple[LevelStep, CefrLevel] | None:
    said, since = learner.preferences.level_offer, learner.edited_at.get("level")
    if learner.level_source != LevelSource.TUTOR or said is None or since is None:
        return None
    last = heard[:BACK_AFTER]
    if (said.came_from is None or now - since > TRYING or len(last) < BACK_AFTER
            or any(_at(talk.level) >= _at(learner.level) for talk in last)):
        return None
    return LevelStep.BACK, said.came_from


def _in_a_row(learner: Learner,
              heard: Sequence[Heard]) -> tuple[LevelStep, CefrLevel] | None:
    last, zone = heard[:IN_A_ROW], zone_of(learner)
    if len(last) < IN_A_ROW or len({t.at.astimezone(zone).date() for t in last}) < DAYS:
        return None
    lowest, *_, highest = sorted((talk.level for talk in last), key=_at)
    lowest = min(lowest, LEVELS[-1], key=_at)
    if _at(lowest) > _at(learner.level):
        return LevelStep.UP, lowest
    if _at(highest) < _at(learner.level):
        return LevelStep.DOWN, highest
    return None


def _at(level: CefrLevel) -> int:
    return list(CefrLevel).index(level)
