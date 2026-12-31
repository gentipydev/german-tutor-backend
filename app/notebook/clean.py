"""A spoken conversation, written down the way one reads a dialogue (NOTEBOOK_HANDOFF.md §2.5).

Two who speak at once cut each other into pieces: the words of both voices arrive mixed, and
every change of voice is a line of its own in `session_turns`. Those lines stay as they are,
because the review and the corrections need them. What the notebook shows is made here:

- the pieces of one sentence are one sentence again, and so are two lines of the same speaker;
- a lone sign goes to its sentence, a missing one is set, an open quotation mark is closed;
- fillers, stutter and false starts go, and a sentence of the tutor's that just stops, by
  itself or because the learner talked over it;
- so does what is only there because it was a call: looking something up, "Bist du noch da?",
  a question asked again after the line was gone or in simpler words after a silence, a goodbye
  that was followed by another one. Unless the other one talks about it.

**Never a new word, never a corrected one:** the learner's mistakes are what they practise
with, so nothing goes that belongs to one (`said`).

These are rules alone, so they hold for every conversation there ever was. What needs
understanding ("Der Zug ist ich suche den Bahnhof"), a small model does after the call, once;
it starts from these lines, and what it changes is checked (app/brain/clean_copy.py)."""

import re
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from typing import Any, Literal, Protocol

from app.live.goodbye import GOODBYE, parts
from app.notebook.marks import locate, words
from app.notebook.sentences import (
    BARE,
    ENDS,
    FEW,
    PHRASE,
    WORD,
    begins,
    capital,
    ended,
    is_false_start,
    is_open,
    is_question,
    last_sentence,
    sentences,
)

Speaker = Literal["tutor", "learner"]


class Piece(Protocol):
    """A stored line (`session_turns`)."""

    seq: int
    speaker: str
    text: str
    start_ms: int | None
    end_ms: int | None


@dataclass(frozen=True)
class Line:
    """A line of the dialogue, and the stored lines it was made of, in order."""

    seqs: tuple[int, ...]
    speaker: Speaker
    text: str

    @property
    def seq(self) -> int:
        return self.seqs[0]

    @property
    def stored(self) -> dict[str, Any]:
        """As `tutor_sessions.clean_lines` keeps it."""
        return {"seqs": list(self.seqs), "speaker": self.speaker, "text": self.text}

    @classmethod
    def of(cls, stored: dict[str, Any]) -> "Line":
        return cls(tuple(stored["seqs"]), stored["speaker"], stored["text"])


def line_with(seq: int, lines: Iterable[Line]) -> int:
    """The number of the line a stored line of the learner's has become part of. If it was
    left out: of theirs before it, or their first."""
    near = None
    for x in lines:
        if seq in x.seqs:
            return x.seq
        if x.speaker == "learner" and (near is None or x.seq < seq):
            near = x.seq
    return seq if near is None else near


def clean(pieces: Iterable[Piece], said: Collection[str] = ()) -> list[Line]:
    """The dialogue. `said`: the words of the mistakes that will be marked in it."""
    lines = []
    for x in _together(list(pieces)):
        text = _tidy(x.text, x.speaker, x.talked_over)
        if not still_there(said, x.text, text):
            text = signed(x.text)  # more would touch a mistake
        if words(text):
            lines.append(Line(tuple(x.seqs), x.speaker, text))
    lines = neighbours(_without_call_talk(lines, said))
    return [replace(x, text=text) if still_there(said, x.text, text := _once_said(x)) else x
            for x in lines]


def neighbours(lines: Iterable[Line]) -> list[Line]:
    """Two lines of the same speaker in a row are one."""
    out: list[Line] = []
    for x in lines:
        if out and out[-1].speaker == x.speaker:
            before = out[-1]
            out[-1] = replace(before, seqs=(*before.seqs, *x.seqs),
                              text=f"{before.text} {x.text}")
        else:
            out.append(x)
    return out


def finds(said: str, text: str) -> bool:
    """Whether the words of a mistake are in it, side by side."""
    return locate(said, [Line((0,), "learner", text)]) is not None


def still_there(said: Collection[str], before: str, after: str) -> bool:
    """Whether every mistake is one still: its words stand side by side, and in one sentence
    if they did. ("Am Abend, ich lese." became "Am Abend. Ich lese.", and both are right.)"""
    def whole(w: str, text: str) -> bool:
        return any(finds(w, s) for s in sentences(text))

    return all(finds(w, after) and (whole(w, after) or not whole(w, before))
               for w in said if finds(w, before))


# ---- The pieces of a sentence ----------------------------------------------------------------

NEAR = 3.5  # seconds: what goes on in the middle of a sentence this soon belongs to it
_THROUGH = 1.2  # they spoke on, through a word or two of the other one's
_OVER = 2.0  # this soon after "Um neun …" they didn't wait for the rest of it
_DOTS_FIRST = re.compile(r"^\s*(?:\.{2,}|…)\s*")
_SIGN_FIRST = re.compile(r"^\s*([.,;:!?])\s*")


@dataclass
class _Open:
    seqs: list[int]
    speaker: Speaker
    text: str
    end: float | None
    between: list["_Open"] = field(default_factory=list)  # the other one's, since then
    talked_over: bool = False  # the tutor, in the middle of a sentence


def _together(pieces: Sequence[Piece]) -> list[_Open]:
    """The pieces put together, each where it began."""
    known = {w for p in pieces for w, _, _ in words(p.text) if len(w) > 4}
    out: list[_Open] = []
    last: dict[str, _Open] = {}
    for p in pieces:
        if p.speaker not in ("tutor", "learner") or not p.text.strip():
            continue
        text, mine = p.text.strip(), last.get(p.speaker)
        start = p.start_ms / 1000 if p.start_ms is not None else None
        end = p.end_ms / 1000 if p.end_ms is not None else start
        gap = (start - mine.end if mine is not None and start is not None
               and mine.end is not None else None)
        if p.speaker == "learner":  # "..." was a voice nobody could make out
            text = _DOTS_FIRST.sub("", _NOISE.sub(" ", text).strip())
        if text and mine is not None and _goes_on(mine, text, gap):
            mine.text = _glue(mine.text, text, gap, known, p.speaker)
            mine.seqs.append(p.seq)
            mine.end = end if end is not None else mine.end
            mine.between.clear()
        elif words(text):
            mine = _Open([p.seq], p.speaker, _SIGN_FIRST.sub("", text), end)
            last[p.speaker] = mine
            out.append(mine)
        else:
            continue
        for who, other in last.items():
            if who != p.speaker:
                if not other.between:
                    other.talked_over = _talks_over(text, start, other)
                other.between.append(mine)
    return out


def joined(pieces: Sequence[Piece]) -> list[Line]:
    """Only put together, with everything still there: for what counts during the call."""
    return [Line(tuple(p.seqs), p.speaker, p.text) for p in _together(pieces)]


def _talks_over(text: str, start: float | None, tutor: _Open) -> bool:
    """Whether the learner didn't let him finish. (After "Und jetzt du. Gestern …" they go on
    with it, or need time.)"""
    if tutor.speaker != "tutor" or start is None or tutor.end is None:
        return False
    begun, theirs = words(last_sentence(tutor.text)), words(text)
    return start - tutor.end <= _OVER and bool(begun and theirs) and begun[0][0] != theirs[0][0]


def _goes_on(before: _Open, text: str, gap: float | None) -> bool:
    """Whether `text` is the rest of what the same speaker had begun."""
    if not before.between:
        return True
    if gap is not None and gap > NEAR:
        return False
    if _SIGN_FIRST.match(text) or text[0].islower():
        return True
    near = gap is not None and gap <= _THROUGH
    if before.speaker == "tutor":  # his sentences have their signs: this one isn't done
        return not ENDS.search(before.text) and (near or gap is None and not begins(text))
    between = sum(len(words(x.text)) for x in before.between)
    return (near and between <= FEW) or (is_open(before.text) and not begins(text))


def _glue(a: str, b: str, gap: float | None, known: Collection[str], speaker: str) -> str:
    if sign := _SIGN_FIRST.match(b):
        rest = b[sign.end():]
        return f"{a}{'' if ENDS.search(a) else sign[1]} {rest}".strip()
    if b[0].islower():
        if _is_half(a, b, known):
            return a + b
        comma = "," if _NEEDS_A_COMMA.match(b) and WORD.search(a[-1:]) else ""
        return f"{a}{comma} {b}"
    if ENDS.search(a):
        return f"{a} {b}"
    if begins(b) or (gap is not None and gap > _THROUGH and not is_open(a)):
        # (The tutor broke off and says something else: his sentences have their signs.)
        return f"{_without_the_cut(a) if speaker == 'tutor' else ended(a)} {b}".strip()
    return f"{a} {b}"


_NEEDS_A_COMMA = re.compile(r"(?:aber|sondern|weil|dass|obwohl)\b")
# What only stands behind another word: "Super" / "markt", "O" / "ven", "Tsch" / "üss".
_SECOND_HALVES = frozenset(
    "abend markt zeit haus häuser zimmer tag tage stunde stunden platz straße bahn hof laden "
    "buch bücher mann frau kind kinder kuchen ofen brot karte karten zettel baum bäume schule "
    "stadt wagen tisch schrank schuhe tasche tüte flasche wasser saft suppe salat fleisch käse "
    "arzt ärztin raum plan woche wochen ende jahr jahre monat nummer name namen wort wörter "
    "satz sätze sprache kurs kurse lehrer lehrerin firma kollege kollegen kollegin termin "
    "prüfung übung fahrt reise flug hafen garten küche wohnung schlüssel telefon rechnung "
    "t te ten tet st en n e ung ungen lich liche lichen ig ige igen isch ische chen lein keit "
    "heit schaft bar nen sen zen üss".split())
_NO_VOWEL = re.compile(r"[^aeiouyäöü]{2,}", re.IGNORECASE)


def _is_half(a: str, b: str, known: Collection[str]) -> bool:
    """Whether the other voice came in the middle of a word."""
    first, second = re.search(r"[^\W\d_]+$", a), WORD.match(b)
    if first is None or second is None:
        return False
    x, y = first.group(), second.group()
    if len(x) == 1 or (_NO_VOWEL.fullmatch(x) and not x.isupper()):
        return True
    if (x + y).lower() in known and y not in known:
        return True
    return y in _SECOND_HALVES and x[0].isupper() and not begins(x) and not is_open(x)


# ---- One line ----------------------------------------------------------------------------------------

_SPACES = re.compile(r"\s+")
_GAP = re.compile(r"\s+(?=[.,!?:;](?:\s|$|[“”\"]))")
_DOTS = re.compile(r"\s*(?:\.{2,}|…)")
_PAUSE = re.compile(r"\s*…\s*(?=\w|„)")
_TWO_SIGNS = re.compile(r"[,;:]+\s*(?=[.!?…])|(?<=[.!?…])\s*[,;:]+(?=\s|$)|(?<=[.!?])\.(?=\s|$)")
_FILLER = r"(?<![\w-])(?:ä+h+m*|ö+h+m*|eh+m+|u+h+m*|h+m+|m{2,})(?![\w-])[,.…]*\s*"
_FILLER_FIRST = re.compile(rf"(^|[.!?]\s+)(?:{_FILLER})+(\w)", re.IGNORECASE)
_FILLER_INSIDE = re.compile(
    rf",\s*(?:{_FILLER})+(?![,.…\s]*(?:ich|du|er|sie|es|wir|ihr|man|weil|dass|aber|wenn|dann)\b)",
    re.IGNORECASE)
_NOISE = re.compile(r"\s*\[[^\]]{0,40}\]")  # "[laughter]", as the recognition writes it
_FILLERS = re.compile(_FILLER, re.IGNORECASE)
_STUTTER = re.compile(r"(?<![\w-])(\w{1,3})-(?=\1\w)", re.IGNORECASE)
_TWICE = re.compile(
    r"(?<!\w)((?:\w+ ){1,3}\w+|ich|du|er|es|wir|und|aber|ein|eine|einen|in|im|auf|aus|bei|mit|"
    r"für|nach|zu|zum|von|vom|ist|habe|bin|mein|meine),? (?=\1(?!\w))", re.IGNORECASE)
# "Drei Dinge: zum Beispiel, ja, nur: Milch": what a voice says while it looks for words.
_BEFORE_A_COLON = re.compile(r"(?:, (?:ja|nein|nur|also|und|genau|gut|okay|mhm))+(?=:)",
                             re.IGNORECASE)
_TWO_COLONS = re.compile(r": (zum Beispiel|also|nämlich|und zwar)(?=:)", re.IGNORECASE)
_AFTER_A_COMMA = re.compile(r"(?<=, )(?=[A-ZÄÖÜ])")
_STRAIGHT = re.compile(r"\"([^\"„“”]*)\"")
_ANEW = re.compile(r"(?:dass|also|nein|ich meine|ich|weil|und|aber)\b", re.IGNORECASE)


def signed(text: str) -> str:
    """With its spaces and signs in order, and no word touched."""
    text = _closed(_STRAIGHT.sub(r"„\1“", _GAP.sub("", _SPACES.sub(" ", text)).strip()))
    return capital(ended(text))


def _tidy(text: str, speaker: str, talked_over: bool = False) -> str:
    text = _SPACES.sub(" ", _DOTS.sub("…", text)).strip()
    text = _FILLER_FIRST.sub(lambda m: m[1] + m[2].upper(), _STUTTER.sub("", text))
    text = _FILLERS.sub("", _FILLER_INSIDE.sub(" ", text))
    if speaker == "learner":
        text = _TWICE.sub("", _apart(_pauses(text)))
        text = _lower_after_commas(text)
    text = _closed(_STRAIGHT.sub(r"„\1“", text))
    text = _TWO_SIGNS.sub("", _GAP.sub("", text)).strip()
    text = _TWO_COLONS.sub(r", \1", _BEFORE_A_COLON.sub("", text))
    if speaker == "tutor":
        text = _without_the_cut(text, talked_over)
    elif text:
        text = ended(text.rstrip(",") if len(words(last_sentence(text))) < FEW else text)
        text = _whole(text)
    text = " ".join(_no_false_starts(sentences(text)))
    return capital(_SPACES.sub(" ", re.sub(r"(?<=\w)…", " …", text)).strip())


def _pauses(text: str) -> str:
    """"Ich habe… eine Katze" was one sentence, spoken slowly."""
    text = re.sub(r"^\s*…\s*", "", text)
    out, at = "", 0
    for m in _PAUSE.finditer(text):
        head, rest = out + text[at:m.start()], text[m.end():]
        begun = last_sentence(head)
        if begins(rest) and not PHRASE.fullmatch(begun):
            out = f"{ended(head)} "
        elif begins(rest):  # "Am Wochenende… Ich bin…"
            out = f"{head} {rest[0].lower()}"
            at = m.end() + 1
            continue
        elif BARE.fullmatch(begun) and _ANEW.match(rest):
            out = head[:len(head) - len(begun)] + rest[:1].upper()  # "Ich mag… wenn du"
            at = m.end() + 1
            continue
        else:
            out = f"{head} "
        at = m.end()
    return out + text[at:]


def _apart(text: str) -> str:
    """Two things they said without a sign between them: "Die Lampe Und jetzt?"."""
    out, at = "", 0
    for m in re.finditer(r"(?<=[\w“]) (?=[A-ZÄÖÜ])", text):
        if begins(text[m.end():]):
            out += ended(text[at:m.start()]) + " "
            at = m.end()
    return out + text[at:]


def _lower_after_commas(text: str) -> str:
    """", Dann" goes on; ", Wie" after another "Wie" begins again."""
    out, at = "", 0
    for m in _AFTER_A_COMMA.finditer(text):
        found = WORD.match(text, m.start())
        if found is None or not begins(text[m.start():]) or text[found.end():][:1] == ",":
            continue
        head, word = out + text[at:m.start()], found.group()
        begun = last_sentence(head)
        first = begun.rstrip(", ").split()
        if first and first[0].lower() == word.lower() and len(first) <= FEW:
            out = head[:head.rindex(begun)] + word  # (as it was: a sentence begins there)
        else:
            out = head + word.lower()
        at = found.end()
    return out + text[at:]


def _closed(text: str) -> str:
    """Every „ gets its “, before its sentence's own sign."""
    out = []
    for i, part in enumerate(text.split("„")):
        if i and not re.search(r"[“”\"]", part):
            m = re.search(r"\s*[.!?…,]*\s*$|(?<=\w)[.!?](?=\s)", part)
            part = f"{part[:m.start()]}“{part[m.start():]}"
        out.append(part)
    return "„".join(out)


def _whole(text: str) -> str:
    """"Kochst du gern? Oder isst du lieber im Café." was a question, too."""
    each = sentences(text)
    for i in range(1, len(each)):
        if each[i - 1].endswith("?") and re.match(r"Oder \w+ .*[^.]\.$", each[i]):
            each[i] = each[i][:-1] + "?"
    return " ".join(each)


def _without_the_cut(text: str, talked_over: bool = False) -> str:
    """The tutor's sentences have their signs. One that just stops goes, or gets its "…" if
    it is all he said; a word or two ("Danke dir,") are enough as they are."""
    each = sentences(text)
    if not each:
        return ""
    last, before = each[-1], each[:-1]
    bare = last.rstrip(" …,:;–—-")
    n = len(words(bare))
    if ENDS.search(last) and not last.endswith("…"):
        return text
    if last.endswith(("“", "”")):  # "… Bewegung: „wohin“" was all of it
        return text + "."
    if last.endswith("…"):  # "Sag mal: Gestern …" is for them to go on
        stops = ":" not in last and "„" not in last and (
            talked_over or is_open(bare) or is_question(bare))
    else:
        stops = n > 2 or not last.endswith(",")
    if not stops:
        return " ".join([*before, last if last.endswith("…") else bare + "."])
    if before:
        return " ".join(before)
    if n > FEW:
        return bare + " …"
    return "" if is_open(bare) or _MAGST_DU.fullmatch(bare) else ended(bare)


_MAGST_DU = re.compile(r"(?:\w+[sß]t du|(?:sollen|wollen|können) wir)(?: \w+)?", re.IGNORECASE)


def _no_false_starts(each: list[str]) -> list[str]:
    return [s for i, s in enumerate(each) if i == len(each) - 1 or not is_false_start(s)]


# ---- What is only there because it was a call -----------------------------------------------------------

_LISTENING = re.compile(r"^(?:mhm|mm-hm)[.!]$", re.IGNORECASE)
_SO = r"^(?:[^,.!?]{1,20}, |(?:ja|okay|ok|gut|gern|klar|ah|oh|(?:einen )?moment)[,.!]? ){0,2}"
_LOOKING = re.compile(
    _SO + r"(?:ich )?(?:schau|guck|seh|check|prüf)e?(?: (?:mal|ganz|kurz|schnell|gleich|eben|"
    r"in meine[nr]? notizen|in den notizen|nach|rein))+(?:, (?:okay|ja))?[.!?…]*$|"
    r"^(?:one moment|hold on|just a (?:second|moment))?,? ?(?:let me|i(?:'|’)ll) (?:just |quickly )?"
    r"(?:check|look)[\w ]*\bnotes[.!…]*$|" + _SO + r"(?:einen )?moment(?: bitte)?[.!…]*$",
    re.IGNORECASE)
_NOTES = re.compile(r"\bnoti[zc]|\bnotes?\b|\bnachschau|\bschaust\b", re.IGNORECASE)
_DO_YOU_NEED_HELP = (r"(?:(?:möchtest|brauchst|willst) du (?:(?:ein bisschen|etwas|meine) )?hilfe|"
                     r"(?:soll|kann) ich dir helfen)")
_ARE_YOU_THERE = re.compile(
    _SO + r"bist du (?:noch|wieder) da(?:, [^\W\d_]+)?"
    rf"(?:,? (?:und|oder) {_DO_YOU_NEED_HELP})?\?$", re.IGNORECASE)
_HELP = re.compile(rf"^(?:(?:und|oder) )?{_DO_YOU_NEED_HELP}\?$", re.IGNORECASE)
_STILL_THERE = re.compile(_SO + r"ich bin (?:noch|wieder) da[.!]$", re.IGNORECASE)
_HEAR_ME = re.compile(_SO + r"(?:kannst du mich (?:noch |jetzt |gut )?hören|hörst du mich(?: noch| "
                      r"jetzt| gut)?)[?.]$", re.IGNORECASE)
_I_HEAR = re.compile(_SO + r"ich (?:höre|kann) dich(?: jetzt| wieder| gut)*(?: hören)?[.!]$",
                     re.IGNORECASE)
_BACK = re.compile(_SO + r"(?:du bist|da bist du|ich bin|da bin ich)(?: ja| jetzt)?"
                   r"(?: wieder da| wieder zurück| wieder| zurück)[.!]$|"
                   r"^(?:kannst|könntest) du (?:bitte )?deinen letzten satz (?:bitte )?noch ?(?:ein)?mal "
                   r"sagen\?$", re.IGNORECASE)
_TROUBLE = re.compile(
    _SO + r"(?:(?:das|die|der|mein|meine) )?(?:mikrofon|mikro|internet|verbindung|netz|wlan|ton|"
    r"handy|app) (?:war|ist)(?: (?:kurz|gerade|eben|leider|wieder|mal|ganz))* "
    r"(?:weg|aus|schlecht|stumm|kaputt|abgestürzt)[.!]$", re.IGNORECASE)
_NEVER_MIND = re.compile(
    r"^(?:(?:(?:das )?macht (?:doch )?nichts|kein(?: problem| stress)|alles gut|nicht schlimm|"
    r"schon gut|jetzt höre ich dich(?: wieder| gut)*|sag einfach, was du sagen wolltest)(?:, |[.!]$))+$",
    re.IGNORECASE)
_ONCE_MORE = re.compile(
    r"^(?:das konntest du nicht hören|das hast du nicht gehört|ich sag(?:e|['’]s)?(?: es)? "
    r"noch ?(?:ein)?mal|noch ?(?:ein)?mal): ", re.IGNORECASE)
_BYE_WORDS = frozenset(
    "tschüss tschüs tschau ciao auf wiedersehen wiederhören bis bald dann morgen später gleich "
    "zum nächsten mal nächste woche und danke dir dank vielen gern bitte okay ok ja gut also "
    "schönen schönes schöne tag abend wochenende noch wieder mach machs mach's s es "
    "montag dienstag mittwoch donnerstag freitag samstag sonntag heute bye".split())


def _without_call_talk(lines: Sequence[Line], said: Collection[str]) -> list[Line]:
    each = [sentences(x.text) for x in lines]
    gone: set[tuple[int, int]] = set()

    def drop(i: int, k: int) -> None:
        if not any(finds(w, each[i][k]) for w in said):
            gone.add((i, k))

    def with_the_answer(i: int, k: int, answer: re.Pattern[str]) -> None:
        """This one, and what the other one says to it in the line before or after."""
        drop(i, k)
        for j in (i - 1, i + 1):
            for n, s in enumerate(each[j]) if 0 <= j < len(lines) else ():
                if answer.search(s):
                    drop(j, n)

    byes: dict[str, list[tuple[int, int]]] = {"tutor": [], "learner": []}
    for i, x in enumerate(lines):
        before = lines[i - 1].text if i else ""
        after = lines[i + 1].text if i + 1 < len(lines) else ""
        if x.speaker == "tutor" and _LISTENING.match(x.text) and not before.endswith("?"):
            drop(i, 0)
            continue
        for k, s in enumerate(each[i]):
            if _only_goodbye(s):
                byes[x.speaker].append((i, k))
            elif x.speaker == "learner":
                if _HEAR_ME.match(s) and any(_I_HEAR.match(a) for a in sentences(after)):
                    with_the_answer(i, k, _I_HEAR)
                elif _TROUBLE.match(s) and _NEVER_MIND.match(next(iter(sentences(after)), "")):
                    drop(i, k)
                    for n, a in enumerate(each[i + 1]):
                        if not _NEVER_MIND.match(a):
                            break
                        drop(i + 1, n)
            elif _LOOKING.match(s) and not _NOTES.search(after):
                drop(i, k)
            elif _ARE_YOU_THERE.match(s):
                with_the_answer(i, k, _STILL_THERE)
                if k + 1 < len(each[i]) and _HELP.match(each[i][k + 1]):
                    drop(i, k + 1)
            elif _BACK.match(s):
                with_the_answer(i, k, _TROUBLE)
    for speaker, found in byes.items():
        for i, k in found:  # once, at the end; unless the other one talks about it
            taken_up = any(
                GOODBYE.search(s) and not _only_goodbye(s) for j in range(i + 1, len(lines))
                if j < i + 5 and lines[j].speaker != speaker for s in each[j])
            if i < found[-1][0] and not taken_up:
                drop(i, k)
    out = []
    for i, x in enumerate(lines):
        if left := [s for k, s in enumerate(each[i]) if (i, k) not in gone]:
            out.append(replace(x, text=capital(" ".join(left))))
    return out


def _only_goodbye(sentence: str) -> bool:
    """"Danke, tschüss Emma!", and nothing else said with it."""
    return parts(sentence) and sum(
        w not in _BYE_WORDS for w, _, _ in words(sentence)) <= 1


def _once_said(line: Line) -> str:
    """Now that it stands together: without a false start, and what the tutor said a second
    time because the line had been gone stands there once."""
    each = _no_false_starts(sentences(line.text))
    if line.speaker == "tutor":
        each = _without_repeats(each)
    return " ".join(each)


def _without_repeats(each: list[str]) -> list[str]:
    for at in range(1, len(each)):
        if _asks_it_simpler(each[at - 1], each[at]):
            return _without_repeats([*each[:at], *each[at + 1:]])
        if _begins_with(each[at], each[at - 1]):
            return _without_repeats([*each[:at - 1], *each[at:]])
        for n in range(min(at, len(each) - at), 0, -1):
            first, again = each[at - n:at], each[at:at + n]
            long = sum(len(words(s)) for s in first) > FEW
            if long and (n > 1 or first[0].endswith("?")) and all(
                    _the_same(a, b) for a, b in zip(first, again, strict=True)):
                return _without_repeats([*each[:at], *each[at + n:]])
    return each


_STANDS_FOR_IT = frozenset("das es und oder also".split())


def _asks_it_simpler(question: str, again: str) -> bool:
    """"Ist das schön oder nicht schön?", a second time in fewer words, because they were
    silent (app/live/guard.py: `MAKE_EASIER`): nothing in it is new."""
    x, y = ([w for w, _, _ in words(s)] for s in (question, again))
    return (question.endswith("?") and again.endswith("?") and FEW < len(y) <= len(x)
            and set(y) - _STANDS_FOR_IT <= set(x))


def _begins_with(again: str, said: str) -> bool:
    """He said it once more to go on from there: "Es gibt Kuchen. Es gibt Kuchen: Magst du
    ihn?"."""
    x, y = ([w for w, _, _ in words(s)] for s in (said, again))
    return FEW < len(x) < len(y) and y[:len(x)] == x


def _the_same(a: str, b: str) -> bool:
    x, y = ([w for w, _, _ in words(_ONCE_MORE.sub("", s))] for s in (a, b))
    return SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.8
