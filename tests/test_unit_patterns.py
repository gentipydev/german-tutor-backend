"""Which rule each exercise of a unit practises (`pattern_key`), so that what
a learner gets right or wrong in a unit counts for the rule. An exercise that
asks for a word and nothing else says so (the tag `vocabulary`)."""

import pytest

from app.brain.catalog import CATALOG
from app.learners.schemas import CefrLevel
from app.pieces.checks import SLOT, built
from app.pieces.content import repo_topics

LEVELS = {"A0", "A1", "A2"}
# What a unit's exercise can test a rule with; the listening ones and the
# matches ask what was heard, and what a word means.
TESTS_GRAMMAR = {"gap", "build", "article"}
UNITS = [t for t in repo_topics() if t.fields["level"] in LEVELS]
EXERCISES = [p for t in UNITS for p in t.pieces if p.type in TESTS_GRAMMAR]


def test_every_exercise_that_tests_grammar_names_its_rule():
    assert len(UNITS) == 12 and len(EXERCISES) == 60
    unnamed = [p.id for p in EXERCISES if (p.pattern_key is None) != ("vocabulary" in p.tags)]
    assert unnamed == []
    # Asked for a word alone.
    assert [p.id for p in EXERCISES if p.pattern_key is None] == [
        "bahnhof.build.2", "wohnung.gap.3", "telefon.gap.2"]


def test_the_rules_named_have_a_grammar_card():
    for p in EXERCISES:
        if p.pattern_key is not None:
            pattern = CATALOG[p.pattern_key]
            assert pattern.min_level in (CefrLevel.A0, CefrLevel.A1, CefrLevel.A2), p.id


def test_an_article_is_about_the_noun_and_nothing_else_here_names_a_rule():
    for topic in repo_topics():
        for p in topic.pieces:
            if p.type == "article":
                assert p.pattern_key == "gender.noun", p.id
            elif p.type not in TESTS_GRAMMAR | {"grammar"}:
                assert p.pattern_key is None and p.tags == (), p.id
        if topic.fields["level"] not in LEVELS:  # B1 to C2: as they were
            assert all(p.pattern_key is None and p.tags == () for p in topic.pieces), topic.id


def stem(word: str) -> str:
    """The first two letters, an umlaut as its vowel: "fährst" is "fahren"."""
    return word.translate(str.maketrans("äöü", "aou"))[:2]


@pytest.mark.parametrize("piece", [p for p in EXERCISES if p.type == "gap" and p.pattern_key],
                         ids=lambda p: p.id)
def test_a_gaps_rule_is_what_tells_its_words_apart(piece):
    """Read again by another road than the one they were assigned by: verb
    forms of one verb are about its ending, prepositions about the
    preposition, a determiner about its case or its owner."""
    words = [w.lower() for w in piece.data["options"]]
    if set(words) <= {"mit", "von", "aus", "seit", "für", "um", "nach", "ins", "im", "in"}:
        wanted = {"preposition.choice"}
    elif set(words) == {"habe", "bin", "hat"}:
        wanted = {"tense.perfekt_auxiliary"}
    elif {stem(w) for w in words} <= {"ha", "is", "si", "bi"}:
        wanted = {"conjugation.sein_haben"}
    elif {w[:4] for w in words} == {"mein"}:
        wanted = {"article.possessive"}
    elif set(words) == {"einen", "ein", "eine"}:
        wanted = {"case.accusative"}
    elif words[0].endswith("n") and "Zimmer" in piece.data["options"]:
        wanted = {"case.dative_preposition"}  # "mit zwei Zimmern"
    elif "müssen" in piece.data["sentence"]:
        wanted = {"conjugation.modal"}  # the infinitive behind it
    else:
        assert len({stem(w) for w in words}) == 1 or words[0] == "nehme", words
        wanted = {"conjugation.ending"}
    assert {piece.pattern_key} == wanted, words


def test_a_builds_rule_is_the_place_of_its_verb():
    """A question's verb goes before the subject or behind its question word,
    a statement's comes second."""
    for p in EXERCISES:
        if p.type != "build" or p.pattern_key is None:
            continue
        sentence = built(p.data["sentence"], p.data["tiles"])
        assert SLOT not in sentence
        if sentence.endswith("?"):
            assert p.pattern_key == "word_order.question", sentence
        elif sentence.startswith("Bitte "):
            assert p.pattern_key == "conjugation.imperative", sentence
        else:
            assert p.pattern_key == "word_order.verb_second", sentence
