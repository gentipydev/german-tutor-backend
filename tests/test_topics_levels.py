"""Eight topics for every level, A0 to C2: each inside its level's spec
(app/topics/spec.py), each level clearly harder than the one before (its
words, sentence length, dialogue or text length, exercises), and within a
level from easier to harder. The units of B1's course are counted apart from its
eight discussions, which aren't units: they go on from A2's."""

from itertools import pairwise

import pytest

from app.grammar import drafts
from app.learners.schemas import CefrLevel
from app.topics.content import topics
from app.topics.spec import (
    LEVEL_SPEC,
    LEVELS,
    UNIT_SPEC,
    main_sentences,
    metrics,
    problems,
    sentences,
)

def after_a2(t) -> bool:
    return t.course is not None and t.level in UNIT_SPEC


TOPICS = [t for t in topics() if not after_a2(t)]
BY_LEVEL = {level: [t for t in TOPICS if t.level == level] for level in LEVELS}
# The units after A2, those that wait for approval as well.
UNITS = [t for t in (*topics(), *(u.content() for u in drafts.units())) if after_a2(t)]


# How many topics each level has, A0 to C2.
PER_LEVEL = [8] * 7


def test_as_many_per_level_as_planned_in_level_order():
    assert [len(BY_LEVEL[level]) for level in LEVELS] == PER_LEVEL
    assert [t.level for t in TOPICS] == [
        level for level, many in zip(LEVELS, PER_LEVEL, strict=True) for _ in range(many)]


@pytest.mark.parametrize("topic", [*TOPICS, *UNITS], ids=lambda t: t.id)
def test_each_topic_is_inside_its_levels_spec(topic):
    assert problems(topic) == []


def test_a_unit_after_a2_is_harder_than_a2_and_easier_than_b2():
    """What is measured: its sentences. What is counted goes on from A2's in the spec
    itself (words, lines, places to answer, exercises, minutes)."""
    sentence = {level: [metrics(t).sentence for t in BY_LEVEL[level]] for level in LEVELS}
    for unit in UNITS:
        assert max(sentence[CefrLevel.A2]) < metrics(unit).sentence < min(
            sentence[CefrLevel.B2]), unit.id
    a2, b1 = LEVEL_SPEC[CefrLevel.A2], UNIT_SPEC[CefrLevel.B1]
    assert b1.minutes > a2.minutes and b1.format == a2.format
    for field in ("exercises", "lines", "choice_points"):
        assert getattr(b1, field)[0] > getattr(a2, field)[1], field
    for field in ("words", "listening"):
        assert getattr(b1, field)[0] >= getattr(a2, field)[1], field


def test_the_units_of_a_level_are_numbered_through():
    """The first four of a level are its core (the app's `LevelCheck.coreUnits`)."""
    for level in UNIT_SPEC:
        numbers = [t.course.unit for t in UNITS if t.level == level]
        assert sorted(numbers) == list(range(1, len(numbers) + 1)), level


@pytest.mark.parametrize("level", LEVELS, ids=lambda level: level.value)
def test_within_a_level_from_easier_to_harder(level):
    scores = [metrics(t).difficulty for t in BY_LEVEL[level]]
    assert scores == sorted(scores), [(t.id, s) for t, s in zip(BY_LEVEL[level], scores,
                                                                 strict=True)]


def test_each_level_is_clearly_harder_than_the_one_before():
    for lower, higher in pairwise(LEVELS):
        a = [metrics(t) for t in BY_LEVEL[lower]]
        b = [metrics(t) for t in BY_LEVEL[higher]]
        # Every topic of the higher level has longer sentences than every
        # topic of the lower one, and takes longer.
        assert max(m.sentence for m in a) < min(m.sentence for m in b), (lower, higher)
        assert max(m.minutes for m in a) < min(m.minutes for m in b), (lower, higher)
        if LEVEL_SPEC[lower].format != LEVEL_SPEC[higher].format:
            # A2 → B1: the format changes (a text to read and arguments to
            # build, in sentences twice as long); its counts start afresh.
            continue
        # In a format: more exercises and questions, as many words or more.
        for field in ("exercises", "questions"):
            assert max(getattr(m, field) for m in a) < min(
                getattr(m, field) for m in b), (lower, higher, field)
        assert max(m.words for m in a) <= min(m.words for m in b), (lower, higher)


def test_the_texts_grow_from_b1_to_c2():
    lengths = [sorted(metrics(t).length for t in BY_LEVEL[level]) for level in LEVELS[3:]]
    for lower, higher in pairwise(lengths):
        assert lower[-1] < higher[0]


def test_the_dialogues_grow_from_a0_to_a2():
    lines = [sorted(metrics(t).length for t in BY_LEVEL[level]) for level in LEVELS[:3]]
    for lower, higher in pairwise(lines):
        assert lower[-1] < higher[0]


def test_sentences_are_split_as_a_reader_reads_them():
    assert sentences("„Ich arbeite gern zu Hause.“ Daniel sieht das anders. Er sagt: "
                     "„Nein!“ Dann geht er.") == [
        "„Ich arbeite gern zu Hause.“", "Daniel sieht das anders.", "Er sagt: „Nein!“",
        "Dann geht er."]
    assert sentences("Das macht 12,40 Euro. Danke!") == ["Das macht 12,40 Euro.",
                                                             "Danke!"]
    baecker = next(t for t in TOPICS if t.id == "baecker")
    assert main_sentences(baecker)[:2] == ["Guten Morgen!", "Was darf es sein?"]
