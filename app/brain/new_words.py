"""Which words of a talk are new to the learner, by rules alone.

The small model lists the words of every exchange (app/brain/analyzer.py), but more than it is
told to: words the learner had just said themselves, "asked" where nobody had asked. In a
beginner's talk of ten minutes that made eleven cards, two of them useful (2026-12-25). So what
gets a card and a place in the vocabulary is decided here, from what was said:

- **asked**: they asked what it means, or what the German for something is, and he told them;
- **taught**: he explained it before they first said it, or they haven't said it at all.

A word they had used by themselves is not new, and neither is a greeting at the start. Words
are compared by their form in the dictionary ("Kuchens" is "Kuchen"), by the usual endings and
the forms of the common strong verbs. Words they have saved themselves never come this way."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace
from functools import lru_cache
from typing import Literal, Protocol

from app.brain.memory import WordMemory
from app.brain.table import Rules, beside

_RULES = Rules()

_HELLO = frozenset((
    "hallo", "hi", "hey", "moin", "servus", "willkommen", "guten morgen", "guten tag",
    "guten abend", "gute nacht", "grüß gott", "tschüss", "tschüs", "ciao", "auf wiedersehen",
    "auf wiederhören", "bis bald", "bis dann", "bis morgen", "bis später", "mach's gut"))
# "Und das da, was ist das?": what he explains then was asked for.
_WHAT_IS_THAT = re.compile(
    r"\bwas (?:ist|heißt|bedeutet|meint|meinst du mit)(?: denn| eigentlich| genau)* (?:das|es)\b|"
    r"\bwhat(?:'s| is| does) (?:that|this|it)\b|"
    r"\b(?:verstehe|kenne) (?:ich )?(?:das|es|dich) nicht\b|\bdas (?:verstehe|kenne) ich nicht\b",
    re.IGNORECASE)


class Said(Protocol):
    speaker: str
    text: str


def only_new(words: Iterable[WordMemory], talk: Sequence[Said]) -> list[WordMemory]:
    """Those of `words` that are new after `talk`, each with whether it was asked for."""
    return [replace(w, source=how) for w in words if (how := how_new(w, talk))]


def how_new(word: WordMemory, talk: Sequence[Said]) -> Literal["asked", "taught"] | None:
    """`talk`: what was said up to the moment the word came up, in order."""
    if _asked_for(word, talk):
        return "asked"
    hello = word.lemma.lower() in _HELLO
    theirs = next((i for i, t in enumerate(talk)
                   if t.speaker == "learner" and uses(t.text, word)), None)
    if theirs is None and not hello:
        return "taught"
    opening = next((i for i, t in enumerate(talk) if t.speaker == "tutor"), None)
    explained = next((i for i, t in enumerate(talk) if t.speaker == "tutor"
                      and not (hello and i == opening) and _explains(t.text, word)), None)
    return "taught" if explained is not None and (theirs is None or explained < theirs) else None


def _asked_for(word: WordMemory, talk: Sequence[Said]) -> bool:
    for i, t in enumerate(talk):
        if t.speaker != "learner":
            continue
        if any(uses(h.word, word) for h in _RULES.asked(t.text)):
            return True
        if (_RULES.wants_german(t.text) or _WHAT_IS_THAT.search(t.text)) and _explains(
                _reply_to(talk, i), word, question=True):
            return True
    return False


def _reply_to(talk: Sequence[Said], at: int) -> str:
    """All he says until they say something of their own again. (Two who speak at once
    cut each other's sentences into pieces.)"""
    out = []
    for t in talk[at + 1:]:
        if t.speaker == "tutor":
            out.append(t.text)
        elif out and len(t.text.split()) > 2:
            break
    return " ".join(out)


def _explains(text: str, word: WordMemory, question: bool = False) -> bool:
    """Whether he explains it there, and doesn't only use it."""
    return uses(text, word) and (
        any(uses(h.word, word) for h in _RULES.taught(text, question))
        or any(p.search(text) for p in beside(word.lemma, word.gloss or "")))


# ---- The same word in another form -----------------------------------------------------------

_SMOOTH = str.maketrans("äöü", "aou")
_ARTICLES = ("der", "die", "das", "ein", "eine", "sich")
_NOUN = "(?:e|en|er|ern|n|s|es|ens|ns|se|sen|nen)?"
_VERB = "(?:e|st|est|t|et|en|n|te|ete|test|etest|ten|eten|tet|etet|end|ende|enden|ender)?"
_OTHER = "(?:(?:er|st|est)?(?:e|en|er|es|em)?)"
# "Ich stehe um sieben auf."
_APART = ("zurück|zusammen|vorbei|statt|teil|fern|ein|aus|auf|ab|an|bei|los|mit|nach|vor|weg|"
          "weiter|zu|um|hin|her")
_TOGETHER = "ver|be|ent|emp|er|zer|ge|miss|über|unter|wider"
# The forms of common verbs that go beyond an ending.
_STRONG = {
    "beginnen": "begann begonn", "bitten": "bat gebet", "bleiben": "blieb", "brechen": "brich brach "
    "broch", "bringen": "bracht", "denken": "dacht", "dürfen": "darf durf", "essen": "iss ass gess",
    "fahren": "fuhr", "fallen": "fiel", "fangen": "fing", "finden": "fand fund", "fliegen": "flog",
    "geben": "gib gab", "gehen": "ging gang", "gewinnen": "gewann gewonn", "haben": "hast hat hatt",
    "halten": "hielt", "heissen": "hiess", "helfen": "hilf half holf", "kennen": "kannt",
    "kommen": "kam", "können": "kann konn", "lassen": "liess", "laufen": "lief", "lesen": "lies las",
    "liegen": "lag leg", "mögen": "mag moch", "müssen": "muss", "nehmen": "nimm nahm nomm",
    "nennen": "nannt", "rufen": "rief", "schlafen": "schlief", "schliessen": "schloss",
    "schneiden": "schnitt", "schreiben": "schrieb", "schwimmen": "schwamm schwomm",
    "sehen": "sieh sah", "sein": "bin bist ist sind seid war gewes", "singen": "sang sung",
    "sitzen": "sass sess", "sprechen": "sprich sprach sproch", "stehen": "stand", "steigen": "stieg",
    "tragen": "trug", "treffen": "triff traf troff", "trinken": "trank trunk", "tun": "tat tan",
    "verlieren": "verlor", "waschen": "wusch", "werden": "wird wurd word", "werfen": "wirf warf worf",
    "wissen": "weiss wuss", "wollen": "will", "ziehen": "zog",
}


def uses(text: str, word: WordMemory) -> bool:
    """Whether the word is in the text, in any of its usual forms."""
    forms, umlauts = _forms(word.lemma, word.pos)
    text = _plain(text)
    return forms.search(text if umlauts else text.translate(_SMOOTH)) is not None


def _plain(text: str) -> str:
    return text.lower().replace("ß", "ss")


@lru_cache(maxsize=4096)
def _forms(lemma: str, pos: str) -> tuple[re.Pattern[str], bool]:
    """What finds the word, and whether it has an umlaut of its own: then "Küche" isn't
    "Kuchen". Without one an umlaut in the text can be its plural or its "du" ("Bäume",
    "bäckst")."""
    parts = lemma.split()
    while len(parts) > 1 and parts[0].lower() in _ARTICLES:
        parts = parts[1:]
    word = _plain(" ".join(parts))
    umlauts = word != word.translate(_SMOOTH)
    if len(parts) != 1:
        forms = r"\s+".join(re.escape(_plain(p)) for p in parts)
    elif pos == "verb":
        forms = _of_a_verb(word)
    elif pos == "noun" or parts[0][:1].isupper():
        forms = re.escape(word) + _NOUN
        if m := re.search(r"(?:um|us|a|o)$", word):  # "Firmen", "Museen"
            forms = f"(?:{forms}|{re.escape(word[:m.start()])}en)"
    else:
        forms = f"(?:{'|'.join(_short(word))}){_OTHER}"
    return re.compile(rf"(?<!\w)(?:{forms})(?!\w)"), umlauts


def _short(stem: str) -> list[str]:
    """"dunkel" and "dunkl(e)", "sammel(n)" and "samml(e)"."""
    out = [re.escape(stem)]
    if len(stem) > 4 and stem.endswith(("el", "er")):
        out.append(re.escape(stem[:-2] + stem[-1]))
    return out


def _of_a_verb(word: str) -> str:
    def stems(verb: str) -> str:
        stem = re.sub(r"(?:en|n)$", "", verb)
        return "|".join([*_short(stem), *_STRONG.get(verb, "").split()])

    whole = rf"(?:ge)?(?:{stems(word)}){_VERB}"
    if (m := re.match(rf"({_APART})(\w{{4,}})$", word)) and m[2].endswith("n"):
        rest = stems(m[2])
        return (rf"{m[1]}(?:ge|zu)?(?:{rest}){_VERB}|"
                rf"(?:{rest}){_VERB}(?!\w)[^.!?]*(?<!\w){m[1]}")
    if (m := re.match(rf"({_TOGETHER})(\w{{4,}})$", word)) and m[2] in _STRONG:
        return rf"{whole}|{m[1]}(?:{stems(m[2])}){_VERB}"
    return whole
