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
              round: int = SLOWLY, person: Person | None = None) -> str:
    """His script for the rehearsal. `mission`: the scene and the sentences, which can be
    the learner's own; all else is the situation's. `person`: whom the learner plays, for
    an app that shows it to them. How it begins stands in `first_turn`, what comes in between
    in `surprising`, how it ends in `SETTLE` and `step_out`."""
    s = situation
    real = ("phone call the learner wants to make about a letter from an office" if s.letter
            else "appointment the learner has")
    lines = [
        f"Today's conversation: a rehearsal of a real {real} ({s.name_de}, {s.name_en}).",
        f"- Your role: {_form(s.mission.role, tutor)} ({s.mission.role.en}). The scene: "
        f"{mission.situation.de}",
        '- In your role say "Sie" to them, never their first name, friendly and calm, as people '
        "there do.",
        *([_ON_THE_PHONE] if s.letter else []),
        "- Three sentences are theirs to say, never yours, not even as a question: "
        f"{_quoted(p.de for p in mission.phrases)}. Give them a chance for each: if one is "
        'missing at the end, only ask once "Gibt es sonst noch etwas?"',
        "- Ask these questions in this order and in these words, each once and where it fits; "
        "leave out what is answered already: "
        + _quoted(q.de for q in (s.second if round == NORMAL else s.questions)),
        "- When they ask or want something, react to that first, briefly, as that person would.",
        _who_they_are(s, person),
    ]
    if facts := [f.de for f in s.facts if not f.tip]:
        lines.append("- To say only if they ask about it, one thing at a time, as that person "
                     f'would ("wir" for your own office): {" ".join(facts)}')
    if papers := _papers(s):
        lines.append("- Papers people bring there, also only if they ask: "
                     f"{'; '.join(p.de for p in papers)}.")
    lines += [
        "- State nothing else as a fact: no other paper, price, fee or amount, deadline, file "
        "number, opening hours or rule. Only when they ask for one, say for example: "
        f'"{_ON_PAPER if s.letter else _ON_A_SHEET}"',
        "- Give no advice about rights, duties or debts. Asked for it, step out of your role for "
        f'a moment: "Kurz als {tutor.name}: {_not_mine(s, learner)}"',
        *([f"- {s.play}"] if s.play else []),
        *_help(round, learner),
        "- Stay in your role, also when they say goodbye in it, until you are told to step out "
        "of it.",
    ]
    return "\n".join(lines) + "\n"


# How they answer there without naming what isn't checked: on the phone nobody can hand
# over a sheet.
_ON_A_SHEET = "Das steht alles auf diesem Blatt. Das gebe ich Ihnen mit."
_ON_PAPER = "Das notiere ich mir. Sie bekommen dazu Post."


def _not_mine(s: Situation, learner: Learner) -> str:
    """As the tutor again, for a moment: the one he plays can't send them to himself."""
    if s.letter:
        where = "Das weiß das Amt selbst oder eine Beratungsstelle."
    else:
        ask = "Fragen Sie" if learner.address == Address.SIE else "Frag"
        where = f"{ask} das am besten beim Termin oder in einer Beratungsstelle."
    return f"Das kann ich nicht beantworten. {where}"


_ON_THE_PHONE = (
    "- The two of you are on the phone. You don't have their letter in front of you: ask what "
    "it says, and never tell them what it says. If they ask where to go or where to send "
    'something: "Die Adresse steht in unserem Brief."')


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
    return (f"- They play somebody made up, shown on their screen: {', '.join(facts)}. You know "
            "none of it yet: never say or spell it for them. After their first answer ask "
            "for the family name alone: have it spelt, then say it back"
            f"{', and the file number, too' if s.letter else ''}. If they say another name, take "
            "it.")


def _papers(s: Situation) -> tuple[Checked, ...]:
    """Those he may name: none on the phone, nor where an office decides case by case, nor at an
    interview, where they have them with them."""
    none = s.letter or s.id == "vorstellungsgespraech" or "Name no paper" in s.play
    return () if none else s.papers


def _help(round: int, learner: Learner) -> list[str]:
    """How fast he speaks, and what he does when they are stuck."""
    early = learner.level in _EARLY
    more = "" if early else " Ask once more about something they have said."
    if round == REAL:
        return ["- Speak as people there do: friendly and quick, in words they can follow, at most "
                f"three short sentences and one question at a time.{more} When they are stuck or "
                "don't know how to say it, only repeat your last sentence, never say what they "
                "could say. No praise, no corrections, only German."]
    speed = ("slowly and simply" if round == SLOWLY and early else
             "at the normal speed for their level")
    stuck = ('offer two answers to choose from ("Sie können sagen: …"), never one of their '
             "sentences" if round == SLOWLY else
             "say it once more, more simply, and offer no answers")
    lines = [f"- How to help: speak {speed}: at most two short sentences and one short question "
             f"at a time, then wait.{more} When they are stuck, {stuck}. Praise briefly. No "
             "grammar lectures."]
    if helped := _MISSION_HELP.get(learner.level):
        lines.append(f"- {helped}")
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


# ---- What the guard tells him on the way and at the end (app/live/guard.py)


def surprising(surprise: Surprise, situation: Situation, tutor: Tutor) -> str:
    """The silent note with which the third round's surprise comes in between, once."""
    words = _form(surprise.phone if situation.letter else surprise.de, tutor)
    return ("Now something comes in between, only this once. Whatever they have just said, your "
            f'whole next turn is exactly this and nothing else: "{words}" (Leave it out only if '
            "they say goodbye, or if somebody may really be in danger.) Then wait for their "
            "answer. After that first answer what they had asked you before it, if you haven't "
            f"yet, and go on where you were. {surprise.then}").rstrip()


# The silent note once all three sentences were said.
SETTLE = (
    "The learner has now said all three sentences. Stay in your role: first answer what they "
    "have just said or asked, and what they asked before that, if you haven't yet. Then bring "
    "the scene to its natural end. If you have asked fewer than three of your questions, ask one "
    "or two more, one at a time, but none that is answered already. At last close the "
    "matter as that person would, in one or two short sentences, and say goodbye in your role. "
    "If they say goodbye before that, only say goodbye back; what they asked with it you answer "
    "first.")


def step_out(situation: Situation, learner: Learner) -> str:
    """Once they have said goodbye in the scene."""
    real = "phone call" if situation.letter else "appointment"
    form = "" if learner.address == Address.SIE else ', and say "du" to them'
    return (f"The scene is over. Step out of your role now: be yourself again{form}. In German, "
            "at their level: one short sentence that names something they really did well in it, "
            f"then good luck for the real {real}, and goodbye. Ask nothing. If you have said all "
            "that already, only say goodbye. If they ask you something after that, answer "
            "briefly and say goodbye again.")


def easier(round: int) -> str:
    """When they look for words: instead of what he is told in every other conversation
    (`MAKE_EASIER` in app/live/guard.py)."""
    how = {
        SLOWLY: "Say your question again more simply, in one short sentence at their level, with "
                "two answers to choose from; only a name you never offer or spell.",
        NORMAL: "Say your last question once more, more simply, in one short sentence at their "
                "level. Offer no answers to choose from.",
        REAL: "Say your last sentence once more, as that person would. Offer no answers to "
              "choose from.",
    }[round]
    return (f"The learner is looking for words. {how} Don't ask whether they are still there, "
            "and don't answer for them.")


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
