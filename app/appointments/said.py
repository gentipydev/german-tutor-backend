"""Whether a learner said one of a rehearsal's three sentences in their own words.

The course counts a phrase of a unit nearly word for word (app/live/mission.py): there
the phrase is what is learned. In a rehearsal the thing counts that they got across:
"Ich kann am Montag nicht kommen" is "Ich kann an dem Tag nicht kommen".

By rules, without a model. A ready sentence has its own (app/appointments/heard.py). For any
other, written for this learner, the words that carry it are compared by their stems, and
those that mean the same at an office count as one. Two thirds of them are enough, in any
order, if

- "nicht" or "kein" is in both or in neither;
- a question was asked where the sentence asks, and with the same question word;
- what it is about, its nouns, is all there, and no other verb in the place of its own;
- it is for the same person: "Können Sie mir …" isn't "Kann ich Ihnen …";
- it was said in one go: in one part of a sentence, or in two that follow each other (in
  more, if it has more itself)."""

import re
from collections.abc import Iterable

from app.appointments.heard import NOT, is_heard, is_known
from app.live.mission import fold, uses
from app.notebook.marks import words

_ENOUGH = 2 / 3

# What nearly every sentence has says nothing about which one it is.
_SMALL = frozenset("""
    ich du er sie es wir ihr mich mir dich dir ihn ihm ihnen uns euch man sich jemand etwas
    der die das den dem des dass ob als wie und oder aber denn weil wenn dann da dort hier
    in im ins an am auf aus bei beim mit von vom zu zum zur für wegen um nach über seit bis ab
    vor unter ohne gegen durch dabei dazu davon damit darüber dafür
    ja nein bitte auch noch schon gern gerne leider mal doch so sehr viel vielen nur jetzt mehr
    vielleicht eigentlich gerade nochmal einmal also okay ok hallo entschuldigung möglich
    haben hab habe hat habt hatte hatten hätte hätten bin ist sind war waren sein wäre
    werde wird werden wurde würde würden kann kannst können könnte könnten konnte
    muss müssen musste möchte möchten will wollen wollte darf dürfen dürfte soll sollen sollte
    gibt geht zeit gestern heute letzte letzten letzter
    """.split())
_SMALL_FORMS = re.compile(r"(?:mein|dein|sein|ihr|unser|eur|ein|dies|jed|all)(?:e[nmrs]?|s)?")

# (Before the words are taken apart.)
_SAID_AS = (
    (re.compile(r"\bgute[nr]? (?:tag|morgen|abend)\b|\bauf wieder\w+\b|"
                r"\bwie geht(?: es|['’]?s)? (?:ihnen|dir|euch)\b"), " "),
    (re.compile(r"\bfür was\b|\bwas (?:ist|sind) (?:das|denn das) für\b|\b(?:warum|wieso|weshalb|wozu)\b"),
     " wofür "),
    (re.compile(r"\bwie ?viel\b"), " was "),
    (re.compile(r"\bwie lange\b"), " wann "),
    (re.compile(r"\bratenzahlung"), " raten zahlung"),
    (re.compile(r"\b(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|morgen|"
                r"übermorgen|januar|februar|märz|april|mai|juni|juli|august|september|oktober|"
                r"november|dezember)\b"), " tag "),
)
_ASKS_WITH = {"wann": "wann", "wer": "wer", "wem": "wer", "wen": "wer", "wo": "wo", "woher": "wo",
              "wohin": "wo", "wofür": "wofür", "was": "was", "welche": "was", "welchen": "was",
              "welcher": "was", "welches": "was", "welchem": "was"}
# "Ist das möglich?", "Geht das?": small words that say it all when nothing else is there.
_IS_POSSIBLE = {"möglich", "geht", "ginge"}
# Said as a wish it is asked for, too: "Ich brauche einen anderen Termin".
_WISHES = re.compile(r"\bich (?:brauche?|bräuchte|möchte|hätte|will|würde)\b")

_ENDINGS = ("ungen", "ung", "ern", "eln", "en", "em", "er", "es", "e", "st", "t", "s")
_PREFIXES = ("aus", "auf", "ein", "mit", "her", "hin", "vor", "an", "ab", "um", "zu")
_UMLAUTS = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})


def _bare(word: str) -> str:
    w = word.translate(_UMLAUTS)
    while True:
        short = next((w[:-len(e)] for e in _ENDINGS if w.endswith(e) and len(w) - len(e) >= 3), w)
        if short == w:
            break
        w = short
    for prefix in _PREFIXES:
        if w.startswith(prefix) and len(w) - len(prefix) >= 3:
            w = w[len(prefix):]
            break
    return w[2:] if w.startswith("ge") and len(w) >= 5 else w  # "gekommen"


# One word in another form, or what means the same at an office.
_SAME = {_bare(word): group.split()[0] for group in (
    "unterlagen papiere dokumente formulare", "bekommen kriegen erhalten bekam",
    "zahlen bezahlen", "helfen hilft geholfen", "sprechen spricht gesprochen sagen reden",
    "anderer neuer späterer früherer", "rufen telefonieren", "nehmen nimmt genommen",
    "verstehen verstanden", "kind tochter sohn", "geben gibt",
    "brief schreiben geschrieben schicken",
    "bringen gebracht", "ziehen gezogen") for word in group.split()}


def _stem(word: str) -> str:
    bare = _bare(word)
    return _SAME.get(bare, bare)


class _Said:
    """A sentence, or a part of one: what carries it, and how it is meant."""

    def __init__(self, text: str) -> None:
        plain = text.casefold()
        for pattern, meant in _SAID_AS:
            plain = pattern.sub(meant, plain)
        found = [w for w, _, _ in words(plain) if len(w) > 1]
        self.asks_with = {_ASKS_WITH[w] for w in found if w in _ASKS_WITH}
        self.denies = any(NOT.fullmatch(w) for w in found)
        carried = [w for w in found if not (
            w in _SMALL or w in _ASKS_WITH or _SMALL_FORMS.fullmatch(w) or NOT.fullmatch(w))]
        self.carried = {_stem(w) for w in carried}
        # (A sentence's first word is written large, too: whether it is one can't be told.)
        large = {w.casefold() for w, at, _ in words(text) if w[0].isupper() and at > 0}
        self.about = {_stem(w) for w in carried if w in large}
        self.does = {_stem(w) for w in carried if w not in large}
        self.for_me = bool({"mir", "mich", "uns"} & set(found))
        self.for_them = "ihnen" in found
        if not self.carried and _IS_POSSIBLE & set(found):
            self.carried = {"möglich"}
        # "Können Sie …", "Erklären Sie …": the verb is first; "Ich …", "Der Termin …": not.
        first = next((w for w in found if w not in ("und", "aber", "bitte", "ja", "nein")), "")
        self.asks = (text.rstrip().endswith("?") or bool(self.asks_with)
                     or re.search(rf"\b{re.escape(first)} sie\b", plain) is not None
                     and first not in ("wenn", "dass", "ob", "weil"))
        self.wishes = _WISHES.search(plain) is not None


_PARTS = re.compile(r"(?<=[.!?;,])\s+|\s+(?=(?:und|aber|weil|denn|oder)\s)", re.IGNORECASE)


def _parts(text: str) -> list[str]:
    return [p for p in _PARTS.split(text) if p.strip()]


def is_said(sentence: str, turns: list[str]) -> bool:
    """Whether one of the three was said in one of `turns`."""
    if is_known(sentence):
        return is_heard(sentence, turns)
    return _word_for_word(sentence, turns) or says(sentence, turns)


def _word_for_word(sentence: str, turns: list[str]) -> bool:
    """As the course counts it, also over two turns, but not with a "nicht" in between."""
    said = [w for turn in turns for w, _, _ in words(turn)]
    if not NOT.search(sentence.casefold()):
        said = [x for w in said for x in ([""] * 3 if NOT.fullmatch(w.casefold()) else [w])]
    return uses(sentence, [fold(w) for w in said])


def says(sentence: str, turns: Iterable[str]) -> bool:
    """Whether one of `turns` says what `sentence` says, by the words that carry it."""
    wanted = _Said(sentence)
    if not wanted.carried:
        return False
    longest = max(2, len(_parts(sentence)))
    for turn in turns:
        parts = _parts(turn)
        if any(_same(wanted, _Said(" ".join(parts[i:i + n])))
               for i in range(len(parts)) for n in range(1, longest + 1)):
            return True
    return False


def alike(a: str, b: str) -> bool:
    """Whether two of a rehearsal's sentences are carried by the same words: "Ich möchte in
    Raten zahlen." and "Kann ich in Raten zahlen?". One said counts for both, and the learner
    practises two sentences instead of three."""
    one, other = _Said(a), _Said(b)
    return (one.carried, one.denies) == (other.carried, other.denies)


def _same(wanted: _Said, said: _Said) -> bool:
    if wanted.denies != said.denies:
        return False
    if wanted.asks != said.asks and (wanted.asks_with or not (wanted.wishes or said.wishes)):
        return False
    if wanted.asks_with and not wanted.asks_with & said.asks_with:
        return False
    if (wanted.for_me and said.for_them and not said.for_me
            or wanted.for_them and said.for_me and not said.for_them):
        return False
    if wanted.about - said.carried or wanted.carried - said.carried and said.does - wanted.carried:
        return False
    needed = len(wanted.carried) + len(wanted.asks_with) + wanted.denies
    there = (len(wanted.carried & said.carried) + len(wanted.asks_with & said.asks_with)
             + wanted.denies)
    return bool(wanted.carried & said.carried) and there / needed >= _ENOUGH - 1e-9
