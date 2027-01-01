"""Checks on what a learner of the course meets, and when: the path, the units
and the practice, held together. Pure: data in, a report out (the same `Report`
as the catalog's own checks, app/pieces/checks.py). `scripts/grammar_path.py`
runs them, and the tests, and GitHub.

- **The path** (`path_report`): every card has a place on it, once; a rule comes
  after the rules it needs; its unit is one of its level; every unit with a
  Grammatik has a rule of its own level.
- **Above a unit's level** (`units_report`): an exercise that tests a rule learnt
  at a higher level, and sentences that use one (found by the words that give it
  away: "weil", "konnte", "größer als"). What is learnt as a whole at that point
  ("Ich hätte gern …") is listed in content/path.json (`phrases`), with why. After
  A2 a rule of a later unit counts as well: there each unit brings its own.
- **Too few exercises** (`practice_report`): a rule needs enough at the level it
  is learnt at for two rounds without a repeat."""

import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field

from app.brain.catalog import CATALOG, DRAFTS
from app.core.course import BEGINNERS
from app.grammar.path import Step
from app.learners.schemas import CefrLevel
from app.pieces.checks import SLOT, Issue, Report, built, said

LEVELS = list(CefrLevel)
# Exercises a rule needs at the level it is learnt at: two rounds of six
# (the app's PracticeRound.goal).
ENOUGH = 12


def above(a: CefrLevel | str, b: CefrLevel | str) -> bool:
    return LEVELS.index(CefrLevel(a)) > LEVELS.index(CefrLevel(b))


def _report(errors: Iterable[Issue], warnings: Iterable[Issue] = ()) -> Report:
    return Report(tuple(errors), tuple(warnings))


# ---- The path --------------------------------------------------------------------------

@dataclass(frozen=True)
class Unit:
    """A unit of the course, as these checks need it."""

    id: str
    level: CefrLevel
    place: int  # its place in its level, from 1
    grammar: bool  # it has a Grammatik
    # (piece id, the rule it tests)
    exercises: tuple[tuple[str, str], ...] = ()
    # (where, the German sentence)
    texts: tuple[tuple[str, str], ...] = ()


def unit_of(topic) -> Unit:
    """From a repo topic (app/pieces/content.py `RepoTopic`)."""
    texts: list[tuple[str, str]] = []
    for p in topic.pieces:
        match p.type:
            case "dialogue":
                texts += [(f"{p.id} {line.get('id', '')}".strip(), said(line))
                          for line in p.data["lines"]]
            case "gap":
                texts.append((p.id, p.data["sentence"].replace(SLOT, p.data["options"][0])))
            case "build" | "hear_build":
                texts.append((p.id, built(p.data["sentence"], p.data["tiles"])))
            case "words":
                texts += [(f"{p.id} {w['de']}", w["example"]["de"])
                          for w in p.data["words"] if "example" in w]
    mission = topic.fields["course"]["mission"]
    texts += [("the Sprechzeit", p["de"]) for p in mission["phrases"]]
    return Unit(topic.id, CefrLevel(topic.fields["level"]), topic.fields["course"]["unit"],
                any(p.type == "grammar" for p in topic.pieces),
                tuple((p.id, p.pattern_key) for p in topic.pieces
                      if p.pattern_key is not None and p.type != "grammar"), tuple(texts))


def path_report(steps: Sequence[Step], cards: Collection[str], units: Sequence[Unit],
                drafts: Collection[str] = ()) -> Report:
    """`cards`: the patterns with a card; `drafts`: those whose card is still a
    draft (on the path, not served)."""
    errors: list[Issue] = []

    def wrong(rule: str, where: str, message: str) -> None:
        errors.append(Issue(rule, where, message))

    by_id = {u.id: u for u in units}
    seen: dict[str, int] = {}
    at = (-1, 0)
    for n, step in enumerate(steps):
        key, unit = step.pattern, by_id.get(step.topic)
        pattern = CATALOG.get(key) or (DRAFTS.get(key) if key in drafts else None)
        if pattern is None or pattern.min_level is None:
            wrong("a_rule_of_the_catalog", key, "The brain's catalog has no such pattern.")
        if key in seen:
            wrong("each_rule_once", key, "It is on the path twice.")
        seen.setdefault(key, n)
        if key not in cards and key not in drafts:
            wrong("a_card_for_every_step", key, "It has no grammar card, not even a draft.")
        for need in step.needs:
            if need not in seen or need == key:
                wrong("needs_come_first", key, f"It needs {need}, which isn't before it.")
        if unit is None:
            wrong("a_unit_of_the_course", key, f"There is no unit {step.topic}.")
            continue
        if unit.level != step.level:
            wrong("a_unit_of_its_level", key,
                  f"It is learnt at {step.level}; {unit.id} is a unit of {unit.level}.")
        if step.station and not unit.grammar:
            wrong("a_unit_with_grammar", key, f"The unit {unit.id} has no Grammatik.")
        place = (LEVELS.index(step.level), unit.place)
        if place < at:
            wrong("in_the_units_order", key, "It comes after a step of a later unit.")
        at = max(at, place)
    for key in sorted(set(cards) - set(seen)):
        wrong("a_place_for_every_card", key, "Its card has no place on the path.")
    for unit in units:
        stations = [s.pattern for s in steps if s.topic == unit.id and s.station]
        if unit.grammar and len(stations) != 1:
            wrong("one_rule_for_a_units_grammar", unit.id,
                  f"Its Grammatik has {len(stations)} rules on the path.")
    return _report(errors)


# ---- Above a unit's level ----------------------------------------------------------------

# Words that give a rule away in a sentence. Few and sure: a check that cries
# wolf isn't read. (Case, gender and endings of one word can't be seen this way.)
_MODALS = (r"kann|kannst|könnt|können|muss|musst|müsst|müssen|will|willst|wollt|wollen|darf|"
           r"darfst|dürft|dürfen|soll|sollst|sollt|sollen|möchte|möchtest|möchtet|möchten")
_BEFORE = r"in|an|auf|bei|mit|von|zu|aus|für|über|um"
# (One with "be-", "ver-" … that ends in -en could be an infinitive.)
_PARTICIPLE = r"(?:\w*ge\w{2,}(?:t|en)|\w+iert|(?:be|ver|er|ent|zer|unter|über)\w{2,}t)"
MARKS: dict[str, re.Pattern[str]] = {key: re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
                                     for key, words in {
    "word_order.verb_final": r"weil|dass|wenn|ob|obwohl|damit|bevor|nachdem",
    "tense.modal_past": r"(?:konnt|musst|wollt|durft|sollt)e(?:st|n|t)?",
    # ("am zwanzigsten Mai" is a date.)
    "comparison.form": (r"\w+er als|mehr als|lieber|besser|am \w+sten(?! (?:Januar|Februar|März|"
                        r"April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\b)"),
    "reflexive.pronoun": (r"(?:freu|treff|meld|setz|interessier|erinner|fühl)\w* "
                          r"(?:ich |du |wir |Sie )?(?:mich|dich|sich|uns|euch)"),
    "article.dieser": r"dies(?:er|e|es|en|em)|jed(?:er|e|es|en|em)|welch(?:er|e|es|en|em)",
    # Before a noun, but for the greetings and "Wie lange …?".
    "adjective.ending": (r"(?<!Wie )(?!guten? (?:Morgen|Tag|Abend|Nacht|Besserung))"
                         r"(?:gut|schön|klein|groß|neu|alt|jung|lang|kurz|stark|nächst|letzt|"
                         r"billig|warm|kalt)(?:e|er|es|en|em) \w+"),
    "conjugation.modal": _MODALS,
    "negation.nicht_kein": r"nicht|kein(?:e|en|em|er|es)?",
    "case.accusative": r"einen|keinen|meinen|deinen|den",
    "case.dative_preposition": (r"(?:mit|bei|von|zu|aus|nach|seit) (?:dem|der|den|einem|einer|"
                                r"mein\w+|dein\w+)|zum|zur|beim|vom"),
    "tense.war_hatte": r"war|warst|waren|wart|hatte|hattest|hatten|hattet",
    "tense.participle": (r"(?:habe|hast|hat|haben|habt|bin|bist|ist|sind|seid)\b.*\b(?:ge\w{2,}"
                         r"(?:t|en)|\w+(?:ge)\w{2,}(?:t|en)|\w+iert)"),
    "article.possessive": r"mein(?:e|en|em|er)?|dein(?:e|en|em|er)?|unser\w*|euer|eure\w*",
    "mood.konjunktiv": r"hätte(?:st|n|t)?|würde(?:st|n|t)?|könnte(?:st|n|t)?|wäre(?:st|n|t)?",
    # "…, die ich suche", "…, in der wir wohnen". (Not "Ja, das ist gut": a main clause has
    # its verb there.)
    "relative.pronoun": (rf"(?<=, )(?:(?:{_BEFORE}) )?(?:der|die|das|den|dem|denen) "
                         r"(?:ich|du|er|es|wir|ihr|man|Sie|mir|mich|dir|dich|ihm|ihn|uns|euch|"
                         r"Ihnen|ihnen)"),
    "passive.werden": rf"(?:werde|wirst|wird|werdet|werden|wurden?)\b[^.!?]*\b{_PARTICIPLE}",
    "passive.modal": rf"(?:{_MODALS}|sollten?|müssten?|könnten?)\b[^.!?]*\b{_PARTICIPLE} werden",
    "case.genitive_preposition": (r"(?:wegen|trotz) (?:des|der|eines|einer|dieses|dieser|"
                                  r"(?:mein|dein|sein|ihr|unser|eur)e[rs])"),
}.items()}


@dataclass(frozen=True)
class Phrase:
    """Something of a higher level that a unit uses, learnt there as a whole."""

    rule: str
    unit: str
    why: str


def marks_in(text: str) -> Iterator[tuple[str, str]]:
    """The rules a sentence gives away, each with the words that do."""
    for key, mark in MARKS.items():
        if found := mark.search(text):
            yield key, found.group()


def units_report(units: Sequence[Unit], steps: Sequence[Step],
                 phrases: Iterable[Phrase] = ()) -> Report:
    by_rule = {s.pattern: s for s in steps}
    places = {u.id: u.place for u in units}

    def still_to_come(rule: str, unit: Unit) -> str | None:
        """Where a rule is learnt, if that is after this unit."""
        step = by_rule.get(rule)
        if step is None and rule in DRAFTS:
            return None  # nobody learns it yet
        level = step.level if step is not None else CATALOG[rule].min_level
        if above(level, unit.level):
            return f"at {level}"
        if level != unit.level or level in BEGINNERS:
            return None
        if step is None:
            return f"later at {level}"
        # (Its own Grammatik is there for it; what follows the unit isn't yet.)
        later = places.get(step.topic, 0) > unit.place
        follows = step.topic == unit.id and not step.station
        return f"after {step.topic}" if later or follows else None

    accepted = {(p.unit, p.rule) for p in phrases}
    used: set[tuple[str, str]] = set()
    errors: list[Issue] = []
    for unit in units:
        for piece, rule in unit.exercises:
            if where_learnt := still_to_come(rule, unit):
                errors.append(Issue(
                    "tests_a_rule_of_its_level", piece,
                    f"It tests {rule}, learnt {where_learnt}; {unit.id} is a unit of "
                    f"{unit.level}."))
        for where, text in unit.texts:
            for rule, words in marks_in(text):
                if (where_learnt := still_to_come(rule, unit)) is None:
                    continue
                used.add((unit.id, rule))
                if (unit.id, rule) not in accepted:
                    errors.append(Issue(
                        "says_nothing_above_its_level", where,
                        f"„{text}“: „{words}“ is {rule}, learnt {where_learnt}; {unit.id} is a "
                        f"unit of {unit.level}. Say it more simply, or list it in "
                        "content/path.json (phrases), with why."))
    warnings = [Issue("a_phrase_that_is_used", unit, f"{rule} is listed for it and not used.")
                for unit, rule in sorted(accepted - used)]
    return _report(errors, warnings)


# ---- Too few exercises -------------------------------------------------------------------

@dataclass
class Practice:
    """How many exercises there are for each rule at each level."""

    counts: dict[str, dict[CefrLevel, int]] = field(default_factory=dict)

    def add(self, rule: str, level: str, n: int = 1) -> None:
        at = self.counts.setdefault(rule, {})
        at[CefrLevel(level)] = at.get(CefrLevel(level), 0) + n


def practice_report(steps: Iterable[Step], practice: Practice,
                    cards: Collection[str] | None = None) -> Report:
    """`cards`: the rules to look at (default: all on the path)."""
    errors, warnings = [], []
    for step in steps:
        if cards is not None and step.pattern not in cards:
            continue
        at = practice.counts.get(step.pattern, {})
        if (n := at.get(step.level, 0)) < ENOUGH:
            errors.append(Issue("enough_exercises", step.pattern,
                                f"{n} exercises at {step.level}, where it is learnt; two rounds "
                                f"take {ENOUGH}."))
        for level, n in sorted(at.items(), key=lambda kv: LEVELS.index(kv[0])):
            if level != step.level and n < ENOUGH:
                warnings.append(Issue("enough_exercises", step.pattern,
                                      f"{n} exercises at {level}; two rounds take {ENOUGH}."))
    return _report(errors, warnings)


def phrases_of(raw: Iterable[Mapping[str, str]]) -> tuple[Phrase, ...]:
    return tuple(Phrase(p["rule"], p["unit"], p["why"]) for p in raw)
