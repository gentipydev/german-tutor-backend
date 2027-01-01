"""The path as it is, and that the checks on it find what they are
for: a card without a place, a rule before what it needs, material above a
unit's level, a rule with too few exercises."""

import json
from dataclasses import replace

import pytest

from app.brain.catalog import CATALOG
from app.grammar import checks
from app.grammar.checks import ENOUGH, Phrase, Practice, Unit, marks_in, unit_of
from app.grammar.path import FILE, Step, path_of, repo_path, step_of, with_cards
from app.learners.schemas import CefrLevel
from app.pieces.content import repo_cards, repo_topics

A0, A1, A2 = CefrLevel.A0, CefrLevel.A1, CefrLevel.A2
STEPS = repo_path()
CARDS = {c.pattern_key for c in repo_cards()}
UNITS = [unit_of(t) for t in repo_topics() if t.fields.get("course")]
PHRASES = checks.phrases_of(json.loads(FILE.read_text())["phrases"])


def rules(report) -> set[str]:
    return {i.rule for i in report.errors}


def at(pattern: str) -> int:
    return next(n for n, s in enumerate(STEPS) if s.pattern == pattern)


# ---- The path as it is --------------------------------------------------------------------

def test_the_path_and_the_units_are_right():
    assert checks.path_report(STEPS, CARDS, UNITS).errors == ()
    report = checks.units_report(UNITS, STEPS, PHRASES)
    assert (report.errors, report.warnings) == ((), ())


def test_every_card_has_its_place():
    assert {s.pattern for s in STEPS} == CARDS and len(STEPS) == len(CARDS) == 42
    # Seventeen units have a Grammatik; the other rules are steps between them.
    assert sum(s.station for s in STEPS) == 17


def test_each_level_has_its_core_rules():
    """What the level's check asks: every one of them, one exercise each."""
    core = {level: [s.pattern for s in STEPS if s.core and s.level == level]
            for level in (A0, A1, A2)}
    assert {level: len(keys) for level, keys in core.items()} == {
        A0: 6, A1: 16, A2: 10}
    # The Grammatik of each of a level's first four units is one (what the level's
    # check stands on; units 5 to 8 are extra); words that look like English ones aren't.
    first_four = {u.id for u in UNITS if u.place <= 4}
    assert all(s.core for s in STEPS if s.station and s.topic in first_four)
    assert {s.pattern for s in STEPS if s.station and s.core and s.topic not in first_four} == {
        "preposition.verb"}
    assert not any(s.core for s in STEPS if s.pattern.startswith("word_choice"))
    # A core rule never needs one that isn't, but for "und, aber, oder, denn".
    by = {s.pattern: s for s in STEPS}
    assert {need for s in STEPS if s.core for need in s.needs if not by[need].core} == {
        "connector.main"}


def test_the_a1_rules_that_first_came_in_a2_units_come_in_a1():
    """The units' own cards (what an app from before shows) had the modal verbs,
    the separable verbs and the Perfekt in A2."""
    before = {t.id: p.pattern_key for t in repo_topics() for p in t.pieces
              if p.type == "grammar" and t.fields["level"] == "A2"}
    assert before == {"arzt": "tense.perfekt_auxiliary", "bahnhof": "conjugation.modal",
                      "wohnung": "adjective.ending", "telefon": "separable.prefix",
                      "kleidung": "article.dieser", "reparatur": "connector.adverb",
                      "urlaub": "tense.choice", "einladung": "preposition.verb"}
    learnt = {s.pattern: s.level for s in STEPS}
    for rule in ("tense.perfekt_auxiliary", "conjugation.modal", "separable.prefix"):
        assert learnt[rule] == A1 and CATALOG[rule].min_level == A1
    now = {s.topic: s.pattern for s in STEPS if s.station and s.level == A2}
    assert now == {"arzt": "case.pronoun", "bahnhof": "word_order.verb_final",
                   "wohnung": "adjective.ending", "telefon": "case.dative_verb",
                   "kleidung": "article.dieser", "reparatur": "connector.adverb",
                   "urlaub": "tense.choice", "einladung": "preposition.verb"}


def test_an_a2_units_new_rule_is_one_its_dialogue_uses():
    said = {u.id: " ".join(text for _, text in u.texts) for u in UNITS}
    assert "Mir" in said["arzt"] and "Ihnen" in said["arzt"]
    assert "ob der Zug" in said["bahnhof"] and "wenn das geht" in said["bahnhof"]
    assert "passt mir" in said["telefon"] and "Passt Ihnen" in said["telefon"]


# ---- What the checks are for ---------------------------------------------------------------

def test_a_card_without_a_place_and_a_step_without_a_card():
    others = [s for s in STEPS if s.pattern != "conjugation.sein_haben"]
    assert rules(checks.path_report(others, CARDS, UNITS)) == {
        "a_place_for_every_card", "needs_come_first"}
    without = checks.path_report(STEPS, CARDS - {"plural.noun"}, UNITS)
    assert rules(without) == {"a_card_for_every_step"}
    # A draft may wait on the path.
    assert checks.path_report(STEPS, CARDS - {"plural.noun"}, UNITS,
                              drafts={"plural.noun"}).ok


@pytest.mark.parametrize(("change", "rule"), [
    (lambda s: [s[5], *s[:5], *s[6:]], "needs_come_first"),
    (lambda s: [*s, s[0]], "each_rule_once"),
    (lambda s: [replace(s[0], topic="nowhere"), *s[1:]], "a_unit_of_the_course"),
    (lambda s: [replace(s[0], topic="arzt"), *s[1:]], "a_unit_of_its_level"),
    (lambda s: [replace(s[0], station=True), *s[1:]], "a_unit_with_grammar"),
    (lambda s: [replace(x, station=False) if x.pattern == "case.accusative" else x for x in s],
     "one_rule_for_a_units_grammar"),
    # (A step after the second unit, before those of the first.)
    (lambda s: [*(x for x in s if x.pattern == "gender.noun"),
                *(x for x in s if x.pattern != "gender.noun")], "in_the_units_order"),
    (lambda s: [replace(s[0], pattern="case.vocative"), *s[1:]], "a_rule_of_the_catalog")])
def test_a_path_that_is_wrong_is_found(change, rule):
    assert rule in rules(checks.path_report(change(list(STEPS)), CARDS, UNITS))


def test_an_exercise_above_its_units_level_is_found():
    hallo = replace(UNITS[0], exercises=(("hallo.gap.9", "case.two_way_preposition"),
                                         ("hallo.gap.1", "conjugation.ending")))
    report = checks.units_report([hallo], STEPS)
    assert [(i.rule, i.path) for i in report.errors] == [
        ("tests_a_rule_of_its_level", "hallo.gap.9")]


@pytest.mark.parametrize(("text", "rule"), [
    ("Ich bleibe hier, weil ich müde bin.", "word_order.verb_final"),
    ("Er konnte nicht kommen.", "tense.modal_past"),
    ("Mein Bruder ist größer als ich.", "comparison.form"),
    ("Ich freue mich auf dich.", "reflexive.pronoun"),
    ("Dieser Zug fährt nach Köln.", "article.dieser"),
    ("Das ist ein neues Auto.", "adjective.ending"),
    ("Ich würde gern kommen.", "mood.konjunktiv")])
def test_a_sentence_above_an_a1_unit_is_found(text, rule):
    unit = Unit("baecker", A1, 1, True, texts=(("baecker.dialogue.1 l1", text),))
    assert rule in dict(marks_in(text))
    found = checks.units_report([unit], STEPS)
    assert [i.rule for i in found.errors] == ["says_nothing_above_its_level"]
    assert rule in found.errors[0].message
    # Said as a whole there, it is listed, with why.
    assert checks.units_report([unit], STEPS, [Phrase(rule, "baecker", "…")]).ok
    # In an A2 unit it is no news (the Konjunktiv II is B1's).
    a2 = replace(unit, id="arzt", level=A2)
    assert checks.units_report([a2], STEPS).ok == (rule != "mood.konjunktiv")


def test_after_a2_what_follows_a_unit_is_still_to_come_in_it():
    """Its own Grammatik is there for its talk. The rules after it aren't yet: said all the
    same, they are listed, and no exercise of the unit tests them."""
    b1 = CefrLevel.B1
    steps = [*STEPS, Step("relative.pronoun", b1, "miete", True),
             Step("passive.werden", b1, "miete", False)]
    said = (("miete.dialogue.1 l1", "Ist das die Lampe, die ich suche?"),
            ("miete.dialogue.1 l2", "Ja, sie wird morgen repariert."))
    unit = Unit("miete", b1, 1, True, (("miete.gap.1", "relative.pronoun"),), said)
    report = checks.units_report([unit], steps)
    assert [(i.rule, i.path) for i in report.errors] == [
        ("says_nothing_above_its_level", "miete.dialogue.1 l2")]
    assert checks.units_report([unit], steps, [Phrase("passive.werden", "miete", "…")]).ok
    asks = replace(unit, exercises=(("miete.gap.1", "passive.werden"),), texts=())
    assert rules(checks.units_report([asks], steps)) == {"tests_a_rule_of_its_level"}
    # In the unit after it nothing is to be said about it any more.
    assert checks.units_report([unit, replace(unit, id="arbeit", place=2)], steps,
                               [Phrase("passive.werden", "miete", "…")]).ok


@pytest.mark.parametrize("text", [
    "Guten Morgen! Wie geht es dir?", "Ich komme aus Spanien.", "Gute Nacht!",
    "Hallo! Ich heiße Lena. Und du?", "Die Tasse kostet zwei Euro."])
def test_a_beginners_sentence_isnt_accused(text):
    assert dict(marks_in(text)) == {}


def test_a_phrase_listed_and_no_longer_used_is_mentioned():
    report = checks.units_report([UNITS[0]], STEPS, [Phrase("case.accusative", "hallo", "…")])
    assert report.ok and [i.rule for i in report.warnings] == ["a_phrase_that_is_used"]


def test_a_rule_with_too_few_exercises_is_found():
    practice = Practice()
    for step in STEPS:
        practice.add(step.pattern, step.level, ENOUGH)
    assert checks.practice_report(STEPS, practice).ok
    practice.counts["gender.noun"][A0] = ENOUGH - 1
    practice.add("gender.noun", "A2", 3)
    del practice.counts["case.pronoun"]
    report = checks.practice_report(STEPS, practice)
    assert [(i.path, i.message.split(" ")[0]) for i in report.errors] == [
        ("gender.noun", "11"), ("case.pronoun", "0")]
    assert [i.path for i in report.warnings] == ["gender.noun"]


# ---- As it is served -------------------------------------------------------------------------

def test_a_rule_without_a_live_card_is_left_out_and_what_needs_it_goes_on():
    steps = [Step("a.one", A0, "hallo", False), Step("a.two", A0, "hallo", False, ("a.one",)),
             Step("a.three", A0, "cafe", False, ("a.two",))]
    served = with_cards(steps, {"a.one", "a.three"})
    assert [(s.pattern, s.needs) for s in served] == [("a.one", ()), ("a.three", ("a.one",))]


def test_the_path_as_an_app_gets_it():
    body = path_of([], CARDS)
    assert body["steps"][at("conjugation.sein_haben")] == {
        "pattern": "conjugation.sein_haben", "level": "A0", "after": "hallo",
        "needs": [], "core": True}
    assert body["steps"][at("case.accusative")] == {
        "pattern": "case.accusative", "level": "A1", "unit": "baecker",
        "needs": ["gender.noun"], "core": True}
    assert "core" not in body["steps"][at("word_choice.other")]
    assert path_of([], CARDS)["version"] == body["version"]
    assert path_of([], CARDS - {"gender.noun"})["version"] != body["version"]


@pytest.mark.parametrize("raw", [
    {"pattern": "a.b", "level": "A0"}, {"pattern": "a.b", "level": "A0", "unit": "x", "after": "y"},
    {"pattern": "a.b", "level": "A0", "unit": "x", "need": []}])
def test_a_step_that_isnt_one_is_refused(raw):
    with pytest.raises(ValueError, match="one place"):
        step_of(raw)


def test_the_apps_fixture_is_the_path_as_it_is_served():
    """The app is tested against the real path (scripts/pieces.py app-data)."""
    from app.pieces.tools import app_path
    from tests.conftest import APP_REPO

    file = APP_REPO / "test" / "grammar" / "path.json"
    if not file.exists():
        pytest.skip("the app's checkout isn't beside this one, or has no path yet")
    assert file.read_text(encoding="utf-8") == app_path()
