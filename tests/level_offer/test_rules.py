"""When another level is suggested (app/level_offer/rules.py), each limit from both sides.
Which talks count is the statement's: tests/integration/test_level_offer_db.py."""

from datetime import UTC, datetime, timedelta
from itertools import product
from uuid import uuid4

import pytest

from app.learners.schemas import CefrLevel, Learner, LearnerPatch, LevelSource
from app.level_offer.rules import Heard, offer_for

NOW = datetime(2026, 12, 30, 18, tzinfo=UTC)
LEVELS = list(CefrLevel)


def learner(level: str = "A1", since: int = 40, **more) -> Learner:
    """Somebody who has had their level for `since` days."""
    return Learner(id=uuid4(), level=level, level_source=LevelSource.SELF_REPORTED,
                   edited_at={"level": NOW - timedelta(days=since)}, **more)


def heard(*levels: str, every: float = 2) -> list[Heard]:
    """Talks in which they spoke at these levels, the last one first, some days apart."""
    return [Heard(NOW - timedelta(days=1 + i * every), CefrLevel(level))
            for i, level in enumerate(levels)]


def suggested(who: Learner, talks: list[Heard], now: datetime = NOW) -> tuple | None:
    offer = offer_for(who, talks, now)
    return offer and (offer.kind.value, offer.level.value, offer.to.value)


def says(who: Learner, taken: bool, talks: list[Heard], at: datetime = NOW) -> Learner:
    """They answer what is suggested to them, as the app sends it."""
    offer = offer_for(who, talks, at)
    body = {"preferences": {"level_offer": {"offer": offer.name, "taken": taken}}}
    if taken:
        body |= {"level": offer.to, "level_source": "tutor"}
    return LearnerPatch.model_validate(body).apply(who, at, at)


def by_hand(who: Learner, level: str, at: datetime) -> Learner:
    return LearnerPatch(level=CefrLevel(level)).apply(who, at, at)


# ---- Three in a row ---------------------------------------------------------------------

@pytest.mark.parametrize("own, talks, expected", [
    ("A1", ["A2", "A2"], None),  # two are too few
    ("A1", ["A2", "A2", "A2"], ("up", "A1", "A2")),
    ("A1", ["A2", "A1", "A2"], None),  # one at their level
    ("A1", ["A2", "A2", "A0"], None),
    ("A1", ["B2", "B1", "B1"], ("up", "A1", "B1")),  # the lowest of the three
    ("A1", ["A2", "A2", "A2", "A1"], ("up", "A1", "A2")),  # the last three alone
    ("A1", ["A1", "A2", "A2", "A2"], None),
    ("B2", ["B1", "B1"], None),
    ("B2", ["B1", "B1", "B1"], ("down", "B2", "B1")),
    ("B2", ["A1", "B1", "A2"], ("down", "B2", "B1")),  # the highest of the three
    ("B2", ["B1", "B2", "B1"], None),
    ("B2", ["B1", "C1", "B1"], None),
    ("B2", ["C2", "C2", "C2"], ("up", "B2", "C1")),  # the app has no C2
    ("C1", ["C2", "C2", "C2"], None),
    ("C2", ["B1", "B1", "B1"], None),
    ("A1", [], None),
])
def test_the_last_three_decide(own, talks, expected):
    assert suggested(learner(own), heard(*talks)) == expected


def test_every_three_talks_at_every_level():
    """All 2,058 of them, against the rule in other words."""
    for own, *talks in product(LEVELS[:-1], LEVELS, LEVELS, LEVELS):
        places, place = sorted(LEVELS.index(t) for t in talks), LEVELS.index(own)
        expected = None
        if places[0] > place and own != "C1":
            expected = ("up", own, LEVELS[min(places[0], 5)])
        elif places[-1] < place:
            expected = ("down", own, LEVELS[places[-1]])
        assert suggested(learner(own), heard(*talks)) == expected, (own, talks)


def test_on_two_different_days_of_their_own_clock():
    evening = datetime(2026, 12, 29, 22, 30, tzinfo=UTC)
    talks = [Heard(evening + timedelta(minutes=m), CefrLevel.A2) for m in (60, 30, 0)]
    # Half past ten, eleven and half past eleven in London: one day. In Berlin the last
    # one was after midnight. And without a time zone the server's day counts.
    assert suggested(learner(timezone="Europe/London"), talks) is None
    assert suggested(learner(timezone="Europe/Berlin"), talks) == ("up", "A1", "A2")
    assert suggested(learner(), talks) is None
    # The other way round: midnight in London is an afternoon in New York.
    talks = [Heard(t.at + timedelta(minutes=45), t.level) for t in talks]
    assert suggested(learner(timezone="Europe/London"), talks) == ("up", "A1", "A2")
    assert suggested(learner(timezone="America/New_York"), talks) is None


# ---- After a no -------------------------------------------------------------------------

def test_after_a_no_the_same_step_waits_for_thirty_days_and_three_new_talks():
    up = ["A2", "A2", "A2"]
    mia = says(learner(), False, heard(*up))
    assert (mia.level, mia.level_source) == ("A1", LevelSource.SELF_REPORTED)

    def later(days: int, new: int) -> tuple | None:
        now = NOW + timedelta(days=days)
        talks = [Heard(now - timedelta(days=1 + i), CefrLevel.A2) for i in range(new)]
        return suggested(mia, (talks + heard(*up))[:3], now)

    assert later(0, 0) is None
    assert later(29, 3) is None
    assert later(30, 2) is None  # one of the three is from before the no
    assert later(30, 3) == ("up", "A1", "A2")
    # Whatever level is at the end of it: it is the same step.
    now = NOW + timedelta(days=10)
    assert suggested(mia, [Heard(now, CefrLevel.B1), *heard("B1", "B1")], now) is None


def test_after_the_second_no_never_again_until_the_level_has_changed():
    up = ["A2", "A2", "A2"]
    mia = says(learner(), False, heard(*up))
    later = NOW + timedelta(days=31)
    talks = [Heard(later - timedelta(days=1 + i), CefrLevel.A2) for i in range(3)]
    mia = says(mia, False, talks, later)
    much = NOW + timedelta(days=400)
    talks = [Heard(much - timedelta(days=1 + i), CefrLevel.A2) for i in range(3)]
    assert suggested(mia, talks, much) is None
    # Another level by hand, and back: then it is a new question.
    mia = by_hand(mia, "B1", much - timedelta(days=20))
    mia = by_hand(mia, "A1", much - timedelta(days=10))
    assert suggested(mia, talks, much) == ("up", "A1", "A2")


def test_a_no_to_one_way_leaves_the_other_open():
    mia = says(learner("A2"), False, heard("B1", "B1", "B1"))
    now = NOW + timedelta(days=9)
    talks = [Heard(now - timedelta(days=1 + i), CefrLevel.A1) for i in range(3)]
    assert suggested(mia, talks, now) == ("down", "A2", "A1")
    mia = says(mia, False, talks, now)
    assert suggested(mia, talks, now + timedelta(days=1)) is None
    # And neither was forgotten over the other.
    assert suggested(mia, heard("B1", "B1", "B1"), NOW + timedelta(days=20)) is None


# ---- The way back -----------------------------------------------------------------------

def test_the_way_back_after_two_talks_below_the_level_they_tried():
    mia = says(learner("A1"), True, heard("A2", "A2", "A2"))
    assert (mia.level, mia.level_source) == ("A2", LevelSource.TUTOR)

    def since(*levels: str, days: float = 3) -> tuple | None:
        """What is suggested so many days later, after these talks, the last first."""
        now = NOW + timedelta(days=days)
        return suggested(mia, [Heard(now - timedelta(hours=1 + i), CefrLevel(level))
                               for i, level in enumerate(levels)], now)

    assert since("A1") is None  # one is too few
    assert since("A1", "A1") == ("back", "A2", "A1")  # (on one day, too)
    assert since("A1", "A2") is None
    assert since("A2", "A1") is None
    assert since("A1", "A0") == ("back", "A2", "A1")  # where they came from
    assert since("A1", "A1", days=28) == ("back", "A2", "A1")
    assert since("A1", "A1", days=28.1) is None
    assert since("A1", "A1", "A1", days=28.1) is None  # (then as always: on two days)


def test_the_way_back_goes_all_the_way():
    mia = says(learner("A1"), True, heard("B1", "B1", "B1"))
    now = NOW + timedelta(days=3)
    talks = [Heard(now - timedelta(hours=i), CefrLevel.A2) for i in range(2)]
    assert suggested(mia, talks, now) == ("back", "B1", "A1")
    back = says(mia, True, talks, now)
    assert (back.level, back.level_source) == ("A1", LevelSource.TUTOR)
    # From there it is no way back any more: nobody tried anything.
    talks = [Heard(now + timedelta(days=1, hours=-i), CefrLevel.A0) for i in range(2)]
    assert suggested(back, talks, now + timedelta(days=1)) is None


def test_a_no_to_the_way_back_is_one_to_the_step_down():
    mia = says(learner("A1"), True, heard("A2", "A2", "A2"))
    now = NOW + timedelta(days=3)
    talks = [Heard(now - timedelta(days=i), CefrLevel.A1) for i in range(3)]
    assert suggested(mia, talks[:2], now) == ("back", "A2", "A1")
    stays = says(mia, False, talks[:2], now)
    assert stays.level == "A2"
    assert suggested(stays, talks, now + timedelta(days=1)) is None
    later = now + timedelta(days=30)
    talks = [Heard(later - timedelta(days=i), CefrLevel.A1) for i in range(3)]
    assert suggested(stays, talks, later) == ("down", "A2", "A1")


def test_a_no_to_the_next_step_up_keeps_the_way_back():
    mia = says(learner("A1"), True, heard("A2", "A2", "A2"))
    now = NOW + timedelta(days=6)
    mia = says(mia, False, [Heard(now - timedelta(days=i), CefrLevel.B1) for i in range(3)], now)
    now += timedelta(days=4)
    talks = [Heard(now - timedelta(hours=i), CefrLevel.A1) for i in range(2)]
    assert suggested(mia, talks, now) == ("back", "A2", "A1")


@pytest.mark.parametrize("source", ["self_reported", "course", "placement", "default"])
def test_no_way_back_from_a_level_that_was_not_suggested(source):
    mia = says(learner("A1"), True, heard("A2", "A2", "A2"))
    mia = mia.model_copy(update={"level_source": LevelSource(source)})
    now = NOW + timedelta(days=3)
    talks = [Heard(now - timedelta(hours=i), CefrLevel.A1) for i in range(2)]
    assert suggested(mia, talks, now) is None


# ---- Its name ---------------------------------------------------------------------------

def test_it_keeps_its_name_as_long_as_it_is_the_same_one():
    mia, up = learner(), heard("A2", "A2", "A2")
    name = offer_for(mia, up, NOW).name
    assert offer_for(mia, heard("A2", "B1", "A2"), NOW + timedelta(days=3)).name == name
    names = {name, offer_for(mia, heard("B1", "B1", "B1"), NOW).name}
    later = NOW + timedelta(days=31)
    talks = [Heard(later - timedelta(days=1 + i), CefrLevel.A2) for i in range(3)]
    names.add(offer_for(says(mia, False, up), talks, later).name)  # asked a second time
    there = by_hand(by_hand(mia, "B2", NOW), "A1", NOW + timedelta(seconds=1))
    names.add(offer_for(there, talks, later).name)  # the same level, but not since then
    assert len(names) == 4 and all(len(n) <= 60 for n in names)
