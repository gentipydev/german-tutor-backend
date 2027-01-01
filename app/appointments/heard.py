"""By which words a ready sentence of a rehearsal is known when a learner says it in
their own way ("heard" in reasons.json).

One line is one way to say it: of each group one word, all in one clause or in up to
three that follow each other. For "Ich habe meine Karte verloren.":

    *karte/girocard verlor/weg./gestohlen -wieder
    *karte/girocard nicht find
    + bus supermarkt gestern

- "verlor" is any word that begins so, "weg." that word alone, "*karte" any word with it
  ("Bankkarte"), "nicht_mehr" two words in a row ("mit_": "mit" and anything after it),
  "@papiere" a group of its own.
- "-wieder": that may not be there.
- "?" in front: only when it is asked. ".": only when it isn't.
- With "nicht" or "kein" the sentence says no, without one it doesn't. "~" in front: both.
- **No other word may be there**: what isn't known here can change everything ("Wann bekomme
  ich die PIN für die Karte?"). Known are the words of the sentence and of its other ways,
  those that never matter ("common"), and those that don't in this one sentence, after a "+".
  With "#" in front there may be any, and with the group "…" there must be one: what the
  learner fills in ("Ich suche Arbeit als …", "Das Medikament heißt …"). Numbers and the name
  after "Frau" or "Herr" are always known."""

import re
from collections.abc import Iterable
from functools import cache

from app.appointments.situations import BY_ID, HEARD, HEARD_WORDS, PEOPLE, every

NOT = re.compile(r"\b(?:nicht|nichts|nie|niemals|niemand|kein(?:e[nmrs]?|s)?)\b")
_NUMBER = (r"\d+|\w*(?:zehn|zwanzig|dreissig|vierzig|fünfzig|sechzig|siebzig|achtzig|neunzig|"
           r"hundert|tausend)(?:s?te[nrs]?)?")
_NAMED = re.compile(r"\b(Frau|Herrn?|Doktor|Dr\.?) [A-ZÄÖÜ][\w-]*")
_CLAUSE = re.compile(r"(?<=[.!?;,:])\s+|\s+(?=(?:und|aber|weil|denn|oder|sondern)\s)", re.IGNORECASE)
_MOST = 3  # clauses
# "Fühlt sich Jona hier wohl?": the child goes by the name on their screen, too, as the
# transcript spells it ("Noah").
_WORDS = {**HEARD_WORDS, "kind": "/".join([HEARD_WORDS["kind"], *(p.child for p in PEOPLE)])}

_FIRST = r"^(?:(?:und|aber|ja|nein|okay|ok|gut|danke|bitte|also|entschuldigung|oder) )*"
# "Was brauchen Sie", not "…, was Sie brauchen".
_WITH_A_WORD = re.compile(
    _FIRST + r"(?:(?:an|auf|bis|ab|seit|in|für|mit|zu|von|um|bei|aus|nach) )?"
    r"(?:wann|wer|wem|wen|wo|woher|wohin|wofür|wozu|warum|wieso|weshalb|was|wie|welche[mnrs]?)\b"
    r"(?! (?:ich|sie|er|es|wir|man|das|die|der|mein\w*|ihre?)\b)|\bob\b")
_VERB_FIRST = re.compile(
    _FIRST + r"(?:(?:kann|könnte|muss|soll|sollte|darf|dürfte|bekomme|kriege|brauche|habe) (?:ich|man|wir)|"
    r"(?:ist|sind|hat|geht|gilt|reicht|reichen|kommt|spielt|gefällt|fühlt|fehlt|fehlen|gibt|gibts|"
    r"passt|wird|kann|muss|soll|darf|läuft|liegt|liegen|kostet) "
    r"(?:es|das|sie|er|die|der|noch|jetzt|alles|mir|sonst|kopien|jemand|(?:mein|ein)\w*)|"
    # (An order counts, too: "Melden Sie sich bald." But not "…, damit Sie es wissen".)
    r"(?!(?:wenn|dass|ob|weil|da|damit|bevor|bis|als|falls|sobald|denn|für|an|auf|bei|von|mit|zu|"
    r"ohne|um|über|was|wer|wem|wen|wann|warum|wieso|weshalb|wie|wo\w*|welche[mnrs]?)\b)"
    r"\w+ sie)\b")


def clauses(text: str) -> list[str]:
    return [c for c in _CLAUSE.split(text) if c.strip()]


def plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", _NAMED.sub(r"\1", text).casefold()))


def is_asked(text: str) -> bool:
    """Whether it is a question, also where the transcript has no question mark."""
    said = plain(text)
    return "?" in text or any(p.search(said) for p in (_WITH_A_WORD, _VERB_FIRST))


def _one_of(group: str) -> str:
    """The regular expression for a group: "weg./*karte/nicht_mehr/@papiere"."""
    found = []
    for word in group.split("/"):
        if word.startswith("@"):
            found.append(_one_of(_WORDS[word[1:]]))
            continue
        bare = re.escape(word.strip("*.").casefold()).replace("_", " ")
        found.append(("" if word.startswith("*") else r"\b") + bare
                     + (r"\b" if word.endswith(".") else ""))
    return "|".join(found)


class _Way:
    def __init__(self, line: str, harmless: str) -> None:
        flags = re.match(r"[?.~#]*", line)[0]
        groups = line[len(flags):].split()
        self._asked = True if "?" in flags else False if "." in flags else None
        no = [g for g in groups if any(NOT.fullmatch(w) for w in g.split("/"))]
        there = [g for g in groups if g not in (*no, "…") and not g.startswith("-")]
        self._there = [re.compile(_one_of(g)) for g in there]
        self._not_there = [re.compile(_one_of(g[1:])) for g in groups if g.startswith("-")]
        self._denies = None if "~" in flags else bool(no)
        self._any, self._filled_in = "#" in flags, "…" in groups
        words = [w for g in there for w in re.split("[/_]", g) if w.strip("*.")]
        self._knows = re.compile("|".join(
            [NOT.pattern, _NUMBER, harmless, *([_one_of("/".join(words))] if words else [])]))

    def matches(self, said: list[str], asked: bool) -> bool:
        """`said`: clauses that follow each other, in plain words."""
        if self._asked not in (None, asked):
            return False
        no = [clause for clause in said if NOT.search(clause)]
        if self._denies is False and no:
            return False
        # ("Kein Problem, ich kann alles zahlen": what is denied is in the clause itself.)
        if self._denies and not any(p.search(clause) for clause in no for p in self._there):
            return False
        whole = " ".join(said)
        if (not all(p.search(whole) for p in self._there)
                or any(p.search(whole) for p in self._not_there)):
            return False
        other = any(not self._knows.search(word) for word in whole.split())
        return other if self._filled_in else self._any or not other


@cache
def _written() -> dict[str, set[str]]:
    """For each ready sentence its own words and those of its other ways."""
    found: dict[str, set[str]] = {}
    for s in (s for id in BY_ID for s in every(id)):
        for phrase, ways in zip(s.mission.phrases, s.ways, strict=True):
            for way in (phrase.de, *ways):
                found.setdefault(phrase.de, set()).update(plain(way).split())
    return found


@cache
def _ways(sentence: str) -> tuple[_Way, ...]:
    lines = HEARD.get(sentence, ())
    more = [w for line in lines if line.startswith("+") for w in line[1:].split()]
    known = {*_WORDS["common"].split(), *_written().get(sentence, ())}
    harmless = _one_of("/".join([*(f"{w}." for w in sorted(known)), *more]))
    return tuple(_Way(line, harmless) for line in lines if not line.startswith("+"))


def is_known(sentence: str) -> bool:
    return sentence in HEARD


@cache
def _made(lines: tuple[str, ...]) -> tuple[_Way, ...]:
    harmless = _one_of("/".join(f"{w}." for w in _WORDS["common"].split()))
    return tuple(_Way(line, harmless) for line in lines)


def is_heard(sentence: str, turns: Iterable[str]) -> bool:
    """Whether one of `turns` says the ready `sentence`."""
    return _one_matches(_ways(sentence), turns)


def is_heard_as(lines: tuple[str, ...], turns: Iterable[str]) -> bool:
    """Whether one of `turns` says it in one of the ways `lines`, written as above."""
    return _one_matches(_made(lines), turns)


def _one_matches(ways: tuple[_Way, ...], turns: Iterable[str]) -> bool:
    for turn in turns:
        parts = clauses(turn)
        said, asked = [plain(p) for p in parts], [is_asked(p) for p in parts]
        for n in range(1, _MOST + 1):
            for i in range(len(parts) - n + 1):
                if any(w.matches(said[i:i + n], any(asked[i:i + n])) for w in ways):
                    return True
    return False
