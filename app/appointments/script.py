"""What the tutor is told: how he plays the learner's own appointment, and how
he asks about it afterwards.

A rehearsal is a role play like a unit's Sprechzeit (app/tutor/persona.py), with
two differences. At an office people say "Sie", so in his role he does too. And
he knows the few facts that are checked and says nothing else as one: what a
real clerk would know, he hasn't read.

About a letter they rehearse a phone call: he has no more of the letter than
they tell him, and he says so."""

import re
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from app.appointments.models import Appointment
from app.appointments.situations import Checked, Person, Situation, Surprise
from app.brain.next_call import clock_of
from app.learners.languages import language_name
from app.learners.schemas import Address, CefrLevel, Learner
from app.topics.schemas import Mission
from app.tutor.persona import _MISSION_HELP, _MISSION_LANGUAGE, _form
from app.tutor.registry import Tutor


# The rounds of a rehearsal: slowly, at a normal speed, as it is there.
ROUNDS = SLOWLY, NORMAL, REAL = 1, 2, 3

_EARLY = (CefrLevel.A0, CefrLevel.A1, CefrLevel.A2)


def rehearsal(situation: Situation, mission: Mission, learner: Learner, tutor: Tutor, *,
              round: int = SLOWLY, person: Person | None = None,
              surprise: Surprise | None = None) -> str:
    """His script for the rehearsal. `mission`: the scene and the sentences, which can be
    the learner's own; all else is the situation's. `person`: whom the learner plays, for
    an app that shows it to them."""
    s = situation
    real, their = (("phone call the learner wants to make about a letter from an office",
                    "phone call") if s.letter else
                   ("appointment the learner has", "appointment"))
    lines = [
        f"Today's conversation: a rehearsal of a real {real} ({s.name_de}, {s.name_en}).",
        f"- Your role: {_form(s.mission.role, tutor)} ({s.mission.role.en}). The scene: "
        f"{mission.situation.de}",
        f'- Set the scene with exactly this one sentence: "{_opening(s, learner, tutor)}" Then '
        "go straight into your role.",
        '- In your role say "Sie" to them, friendly and calm, as people there do.',
        *([_ON_THE_PHONE] if s.letter else []),
        "- The learner should manage to say these three things: "
        f"{_quoted(p.de for p in mission.phrases)}. Give them a chance for each; never read "
        "the list out.",
        "- Ask these questions in this order, each where it fits; leave out what they have told "
        "you already: "
        + _quoted(q.de for q in (s.second if round == NORMAL else s.questions)),
        _who_they_are(s, person),
        f"- What is checked: {' '.join(f.de for f in s.facts)}",
    ]
    if papers := _papers(s):
        lines.append(f"- Papers people bring there: {'; '.join(p.de for p in papers)}.")
    lines += [
        "- State nothing else as a fact: no other paper, fee or amount, deadline, file number, "
        "opening hours or rule. Asked for one, answer as that person would, but without it, for "
        f'example: "{_ON_PAPER if s.letter else _ON_A_SHEET}"',
        "- Give no advice about rights, duties or money. For such a question, step out of your "
        "role for one sentence: the office itself or an advice centre answers that.",
        *([f"- {s.play}"] if s.play else []),
        *_help(round, learner),
        *([f'- Once, about halfway, this comes up: "{surprise.phone if s.letter else surprise.de}" '
           "Wait for their answer, then go on."] if surprise else []),
        "- Stay in your role, also when they say goodbye in it: answer as that person, and "
        "wait. Step out of it only when you are told to: then one sentence that names something "
        f"they did well, good luck for the real {their}, and goodbye.",
    ]
    return "\n".join(lines) + "\n"


# How they answer there without naming what isn't checked: on the phone nobody can hand
# over a sheet.
_ON_A_SHEET = "Das steht alles auf diesem Blatt. Das gebe ich Ihnen mit."
_ON_PAPER = "Das notiere ich mir. Sie bekommen dazu Post."

_ON_THE_PHONE = (
    "- The two of you are on the phone. You don't have their letter in front of you: ask what "
    "it says, and never tell them what it says.")


def _quoted(texts: Iterable[str]) -> str:
    return "; ".join(f'"{t}"' for t in texts)


def _who_they_are(s: Situation, person: Person | None) -> str:
    if person is None:
        return "- Ask for no real personal details; an invented answer is fine." + (
            " When you ask for the file number, tell them to make one up, never to read out the "
            "real one, and say it back slowly." if s.letter else "")
    facts = [f"{person.first} {person.family}", f"born {person.born}", person.address,
             f"phone {person.phone}"]
    if s.letter:
        facts.append(f"file number {person.file}")
    if s.id == "kita":
        facts.append(f"child {person.child}, {person.child_age} years old")
    return (f"- They play somebody made up, shown on their screen: {', '.join(facts)}. "
            "Have the family name spelt once, and say it back"
            f"{', and so the file number' if s.letter else ''}. If they say another name, take "
            "it. Never say theirs before they have.")


def _papers(s: Situation) -> tuple[Checked, ...]:
    """Those he may name: on the phone, and where an office decides case by case, none."""
    return () if s.letter or "Name no paper" in s.play else s.papers


def _help(round: int, learner: Learner) -> list[str]:
    """How fast he speaks, and what he does when they are stuck."""
    early = learner.level in _EARLY
    more = "" if early else " Ask once more about something they have said."
    if round == REAL:
        return ["- Speak as people there do: short, friendly and quick, in words they can follow."
                f"{more} When they are stuck, say it once more, and offer no answers. No praise "
                "and no corrections, and only German."]
    speed = ("slowly and simply" if round == SLOWLY and early else
             "at the normal speed for their level")
    stuck = ("offer two answers to choose from" if round == SLOWLY else
             "say it once more, more simply, and offer no answers")
    lines = [f"- How to help: speak {speed}. One short question at a time, then wait.{more} When "
             f"they are stuck, {stuck}. Praise briefly. No grammar lectures."]
    if early:
        lines.append(f"- {_MISSION_HELP[learner.level]}")
    lang = language_name(learner.explanation_language)
    return [*lines, f"- {_MISSION_LANGUAGE[learner.explanation_amount].format(lang=lang)}"]


def _opening(s: Situation, learner: Learner, tutor: Tutor) -> str:
    return _form(s.opening_sie if learner.address == Address.SIE else s.mission.opening, tutor)


def first_turn(situation: Situation, learner: Learner, tutor: Tutor) -> str:
    who = learner.display_name or "the learner"
    begin = "answer the phone in your role" if situation.letter else "go straight into your role"
    return (f"Say hello to {who} in one short German phrase. Then set the scene with exactly "
            f'this sentence: "{_opening(situation, learner, tutor)}" Then {begin} with exactly '
            f'these words: "{situation.first_words.de}" And wait for their answer.')


# ---- How a rehearsal ends: what the guard tells him (app/live/guard.py)


def settle(surprise: Surprise | None) -> str:
    """The silent note once all three sentences were said."""
    first = "If you have asked fewer than three of your questions, ask one or two more first, " \
            "one at a time."
    if surprise is not None:
        first += " If what comes up halfway hasn't come up yet, let it come up now."
    return ("The learner has now said all three sentences. Stay in your role and bring the scene "
            f"to its natural end. {first} Then close the matter as that person would, and say "
            "goodbye in your role.")


def step_out(situation: Situation, learner: Learner) -> str:
    """Once they have said goodbye in the scene."""
    real = "phone call" if situation.letter else "appointment"
    form = "" if learner.address == Address.SIE else ', and say "du" to them'
    return (f"The scene is over. Step out of your role now: be yourself again{form}. In German, "
            "at their level: one short sentence that names something they really did well in it, "
            f"then good luck for the real {real}, and goodbye. Ask nothing. If you have said all "
            "that already, only say goodbye. If they ask you something after that, answer "
            "briefly and say goodbye again.")


def easier(round: int) -> str | None:
    """When they look for words; None: as in every other conversation, with two answers to
    choose from."""
    if round == SLOWLY:
        return None
    again = ("your last question once more, more simply, in one short sentence at their level"
             if round == NORMAL else "your last sentence once more, as that person would")
    return (f"The learner is looking for words. Say {again}. Offer no answers to choose from. "
            "Don't ask whether they are still there, and don't answer for them.")


QUESTION = "Wie war der Termin?"
INTERVIEW_QUESTION = "Wie war das Vorstellungsgespräch?"
CALL_QUESTION = "Wie war der Anruf?"
_NO_RIGHTS = "about anything private, and give no advice about rights."
_NOTHING_PRIVATE = f"Don't ask why they were there or {_NO_RIGHTS}"
# The app says of a letter: "Nico merkt sich nur den Tag, nicht, was im Brief steht." So
# what he is told names no kind of letter.
_NOT_THE_LETTER = f"Don't ask what it was about or {_NO_RIGHTS}"
_NOT_YET = "If they haven't phoned yet, that is fine: no pressure."
_REACT = "React warmly to what they tell you and go on from there."

# "Wie war der Anruf?", "Hast du schon angerufen?", "Wie war das Telefonat mit dem Amt?";
# not "Schön, dass du anrufst!".
_THE_CALL = re.compile(r"\b(anruf|angerufen|telefon\w*|amt)\b")


def asks(a: Appointment) -> str:
    """The question afterwards, in his words."""
    if a.situation.letter:
        return CALL_QUESTION
    return INTERVIEW_QUESTION if a.situation_id == "vorstellungsgespraech" else QUESTION


def is_asked(said: str, a: Appointment) -> bool:
    """Whether his words are that question: he may put it his own way, but not without the
    appointment or its place in it ("Wie war es bei der Bank?"), nor without the call."""
    words = said.lower()
    if a.situation.letter:
        return _THE_CALL.search(words) is not None
    place = a.situation.name_de.lower().removesuffix("praxis")  # "beim Arzt"
    return any(w in words for w in ("termin", "vorstellungsgespräch", place))


def question(a: Appointment, learner: Learner, now: datetime) -> str:
    """How he opens the first talk after the appointment."""
    if a.situation.letter:
        return (f"They wanted to phone an office {_when(a, learner, now)}; you two may have "
                f"rehearsed it. Open with the question '{asks(a)}' Then pause and listen. "
                f"{_NOT_YET} {_REACT} {_NOT_THE_LETTER}")
    return (f"They had an appointment {_when(a, learner, now)} ({a.situation.name_en}) that you "
            f"two may have rehearsed. Open with the question '{asks(a)}' Then pause and listen. "
            f"{_REACT} {_NOTHING_PRIVATE}")


def has_asked(a: Appointment, learner: Learner, now: datetime) -> str:
    """The same where the two write: his first line has asked already."""
    if a.situation.letter:
        return (f"They wanted to phone an office {_when(a, learner, now)}; you two may have "
                f"rehearsed it, and your first line asks how it was. {_NOT_YET} {_REACT} "
                f"{_NOT_THE_LETTER}\n")
    return (f"They had an appointment {_when(a, learner, now)} ({a.situation.name_en}) that you "
            f"two may have rehearsed, and your first line asks how it was. {_REACT} "
            f"{_NOTHING_PRIVATE}\n")


def to_come(ahead: Sequence[Appointment], learner: Learner, now: datetime) -> str:
    """What he knows of the next appointment and the next call to an office: the day and the
    kind of place, never the reason, which the app keeps for itself."""
    plans = []
    for a in ahead:
        when = _when(a, learner, now)
        place = ", ".join(dict.fromkeys((a.situation.name_de, a.situation.name_en)))
        plans.append(f"want to phone an office {when}" if a.situation.letter else
                     f"have an appointment {when} ({place})")
    why = {(False,): "why they go there or", (True,): "why they phone or"}.get(
        tuple(a.situation.letter for a in ahead), "why, or")
    return (f"They {', and they '.join(plans)}. Come to it once, where "
            "it fits, as when they speak of that day. They can rehearse it with you in the app, "
            f'under "Termin üben". You don\'t know what it is about: never ask {why} '
            f"{_NO_RIGHTS}\n")


def _when(a: Appointment, learner: Learner, now: datetime) -> str:
    """On the learner's own clock; one still to come with its time, if that is known."""
    zone = clock_of(learner) or UTC
    there, here = a.at.astimezone(zone), now.astimezone(zone)
    days = (there.date() - here.date()).days
    if a.over_at <= now:
        return {0: "today", -1: "yesterday"}.get(days, f"on {there:%A}" if days > -7
                                                 else f"{-days} days ago")
    day = {0: "today", 1: "tomorrow"}.get(days, f"on {there:%A}" if days < 7
                                          else f"on {there:%A, %-d %B}")
    return day if a.fact.day_only else f"{day} at {there:%-H:%M}"
