"""The places a learner has an appointment at, and the letters they get from an
office, each with the reasons people go there for. A reason is a rehearsal of its
own: who the tutor plays, the scene, his first words, three sentences for the day,
the five questions people there ask, and the papers and facts that are checked. Each
fact has its source and the day it was read; nothing else is ever said as a fact. For
the day itself there are the line to show, what to say when one doesn't understand, and
a few numbers.

The texts are in `reasons.json`, German and English side by side. For words of the
learner's own that fit no offered reason each place has a general version: that is
what `SITUATIONS`, `LETTERS` and `BY_ID` hold. An offered reason is a `Situation`
with the same id and a `reason`.

A letter's rehearsal is the phone call to the office that sent it: its day is the
one on which they want to phone.

Only language, never advice: a question about rights goes back to the office or
an advice centre (app/appointments/script.py says so to the tutor).

`tests/appointments/test_situations.py` holds every one of them to the check its
personal version must pass (app/appointments/check.py)."""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.topics.schemas import BothForms, Example, Mission, Phrase, Role

GENERAL = "general"


@dataclass(frozen=True)
class Checked:
    """One fact, or one paper to bring, as the learner may read it."""

    de: str
    en: str
    source: str  # who says so
    url: str
    read: date
    tip: bool = False  # only for the learner: nothing the person he plays would say


@dataclass(frozen=True)
class Number:
    """A number worth having there: 112 at the doctor's."""

    number: str  # as it is written: "116 116"
    dial: str
    what: Checked


@dataclass(frozen=True)
class Question:
    """What that person says to them, with a short and a fuller good answer; None: it
    asks for none of ours. "…" is the place for the learner's own."""

    de: str
    en: str
    short: Example | None
    full: Example | None


@dataclass(frozen=True)
class Situation:
    """`id` is stored and stays."""

    id: str
    name_de: str  # in the list: "Bürgeramt"
    name_en: str
    # What the tutor knows of it afterwards ("Was Nico weiß"): the kind of place,
    # never the reason.
    fact_de: str
    mission: Mission
    # His opening for a learner who says Sie; `mission.opening` is the one with du.
    opening_sie: BothForms
    # How he begins in his role.
    first_words: Question
    # Other natural ways to say each of the mission's three phrases.
    ways: tuple[tuple[str, ...], ...]
    questions: tuple[Question, ...]  # the five that people there ask
    second: tuple[Question, ...]  # the same in another order, as natural there
    papers: tuple[Checked, ...]
    facts: tuple[Checked, ...]
    # What people go there for: the app offers them, so nobody has to type. An offered
    # reason has itself here, first as it is, then as it was called before.
    matters: tuple[tuple[str, str], ...]
    # Which reason this is, for this id alone.
    reason: str = GENERAL
    # The reason for an appointment here can be one of the things we never keep:
    # the learner's own wording stays out of the database.
    sensitive: bool = False
    # How the tutor plays it, if there is something to say about that.
    play: str = ""
    # A letter they got: they phone the office about it, nobody goes anywhere.
    letter: bool = False
    # What the place is called elsewhere: "Bürgerbüro".
    other_names: tuple[str, ...] = ()
    # What to bring isn't the same everywhere (`ASK_FIRST`).
    ask_first: bool = False
    numbers: tuple[Number, ...] = ()


@dataclass(frozen=True)
class Person:
    """Somebody we made up, for the learner to be in a rehearsal: nobody has to say
    their real name there. The names are worth spelling."""

    first: str
    family: str
    born: str
    address: str
    file: str  # the number on their letter
    phone: str
    child: str
    child_age: int


@dataclass(frozen=True)
class Surprise:
    """What can come in between, as it does there: it names no paper and no rule. Both forms:
    the colleague who takes over speaks with the tutor's voice."""

    de: BothForms
    phone: BothForms  # the same on the phone
    fits: tuple[str, ...]
    not_for: tuple[str, ...]  # reasons: "bank.karte_verloren"
    then: str = ""  # how he goes on after it

    def is_for(self, s: Situation) -> bool:
        return s.id in self.fits and f"{s.id}.{s.reason}" not in self.not_for


_TEXTS = json.loads(Path(__file__).with_name("reasons.json").read_text(encoding="utf-8"))


def _both(d: dict | None) -> Example | None:
    return Example(de=d["de"], en=d["en"]) if d else None


def _checked(d: dict) -> Checked:
    return Checked(d["de"], d["en"], d["source"], d["url"], date.fromisoformat(d["read"]),
                   d.get("tip", False))


_PAPERS = {id: _checked(d) for id, d in _TEXTS["papers"].items()}
_FACTS = {id: _checked(d) for id, d in _TEXTS["facts"].items()}
_NUMBERS = {n: Number(n, d["dial"], _checked(d)) for n, d in _TEXTS["numbers"].items()}


def _asked(d: dict) -> Question:
    return Question(d["de"], d["en"], _both(d.get("short")), _both(d.get("full")))


def _question(q: str | dict) -> Question:
    """By its id; with answers of this reason's own, if it has them."""
    own = q if isinstance(q, dict) else {"id": q}
    return _asked(_TEXTS["questions"][own["id"]] | own)


def _version(place: dict, r: dict, matters: list[tuple[str, str]]) -> Situation:
    role, opening, first = r["role"], r["opening"], r["first_words"]
    questions = tuple(map(_question, r["questions"]))
    return Situation(
        id=place["id"], reason=r["id"], name_de=place["name"]["de"], name_en=place["name"]["en"],
        fact_de=place["fact_de"], sensitive=place["sensitive"], letter=place["letter"],
        mission=Mission(role=Role(**role), situation=_both(r["scene"]),
                        opening=BothForms(**opening["du"]),
                        phrases=[Phrase(de=s["de"], en=s["en"]) for s in r["sentences"]]),
        opening_sie=BothForms(**opening["sie"]), first_words=_asked(first),
        ways=tuple(tuple(s["other"]) for s in r["sentences"]),
        questions=questions, second=tuple(questions[int(n) - 1] for n in r["second"]),
        papers=tuple(_PAPERS[id] for id in r["papers"]),
        facts=tuple(_FACTS[id] for id in r["facts"]),
        matters=tuple(matters), play=r.get("play", ""),
        other_names=tuple(place.get("other_names", ())), ask_first=r.get("ask_first", False),
        numbers=tuple(_NUMBERS[n] for n in r.get("numbers", ())))


def _surprise(s: dict) -> Surprise:
    said, phone, his = s["de"], s.get("phone", s)["de"], s.get("m", {})
    return Surprise(BothForms(m=his.get("de", said), f=said),
                    BothForms(m=his.get("phone", phone), f=phone),
                    tuple(s["fits"]), tuple(s.get("not_for", ())), s.get("then", ""))


def _matters(r: dict) -> list[tuple[str, str]]:
    m = r["matter"]
    return [(m["de"], m["en"]), *([(m["before"], m["en"])] if "before" in m else [])]


def _general(place: dict) -> Situation:
    return _version(place, place["general"], [_matters(r)[0] for r in place["reasons"]])


SITUATIONS: tuple[Situation, ...] = tuple(map(_general, _TEXTS["places"]))
# What a letter says is often private (money, the residence), so none of their
# words about one are kept: each is `sensitive`.
LETTERS: tuple[Situation, ...] = tuple(map(_general, _TEXTS["letters"]))

BY_ID: dict[str, Situation] = {s.id: s for s in (*SITUATIONS, *LETTERS)}

# The offered ones of each place, in the order the app shows them.
REASONS: dict[str, tuple[Situation, ...]] = {
    p["id"]: tuple(_version(p, r, _matters(r)) for r in p["reasons"])
    for p in (*_TEXTS["places"], *_TEXTS["letters"])}

PEOPLE: tuple[Person, ...] = tuple(Person(**p) for p in _TEXTS["people"])
SURPRISES: tuple[Surprise, ...] = tuple(map(_surprise, _TEXTS["surprises"]))

# Under the papers, where what to bring isn't the same everywhere.
ASK_FIRST: Checked = _checked(_TEXTS["ask_first"])
# For the day itself: what one says first on the phone, the line to show at a counter, and
# what to say when one doesn't understand, there and on the phone.
PHONE_HELLO: Example = _both(_TEXTS["phone_hello"])
SHOW: Example = _both(_TEXTS["show"])
NOT_UNDERSTOOD: tuple[Example, ...] = tuple(map(_both, _TEXTS["not_understood"]))
NOT_UNDERSTOOD_PHONE: tuple[Example, ...] = tuple(
    _both(x.get("phone", x)) for x in _TEXTS["not_understood"])

# How a ready sentence is known when it is said in another way (app/appointments/heard.py).
HEARD_WORDS: dict[str, str] = _TEXTS["heard_words"]
HEARD: dict[str, list[str]] = _TEXTS["heard"]


def like(situation: Situation) -> list[str]:
    """The ids of the same sort: places one goes to, or letters."""
    return [s.id for s in BY_ID.values() if s.letter == situation.letter]


def every(situation_id: str) -> tuple[Situation, ...]:
    """All versions of a place: its reasons, and the general one last."""
    return (*REASONS[situation_id], BY_ID[situation_id])


def named(situation_id: str, reason: str | None) -> Situation | None:
    """The version with this name; None: there is none."""
    return next((s for s in every(situation_id) if s.reason == reason), None)


def offered(situation_id: str, matter: str) -> Situation | None:
    """The offered reason whose words these are: an app sends back what was tapped."""
    said = " ".join(matter.split())
    return next((s for s in REASONS[situation_id] if any(de == said for de, _ in s.matters)), None)


def played(situation_id: str, mission: Mission | None) -> Situation:
    """The version a stored rehearsal was made from. No two reasons have the same
    opening, so none of them has to be stored; the general one for an appointment
    from before there were reasons."""
    general = BY_ID[situation_id]
    if mission is None:
        return general
    return next((s for s in REASONS[situation_id] if s.mission.opening == mission.opening), general)
