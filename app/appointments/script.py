"""What the tutor is told: how he plays the learner's own appointment, and how
he asks about it afterwards.

A rehearsal is a role play like a unit's Sprechzeit (app/tutor/persona.py), with
two differences. At an office people say "Sie", so in his role he does too. And
he knows the few facts that are checked and says nothing else as one: what a
real clerk would know, he hasn't read.

About a letter they rehearse a phone call: he has no more of the letter than
they tell him, and he says so."""

from datetime import UTC, datetime

from app.appointments.models import Appointment
from app.appointments.situations import Situation
from app.brain.next_call import clock_of
from app.learners.languages import language_name
from app.learners.schemas import Address, CefrLevel, Learner
from app.topics.schemas import Mission
from app.tutor.persona import _MISSION_HELP, _MISSION_LANGUAGE, _form
from app.tutor.registry import Tutor


def rehearsal(situation: Situation, mission: Mission, learner: Learner, tutor: Tutor) -> str:
    """His script for the rehearsal."""
    m = mission
    phrases = "; ".join(f'"{p.de}" ({p.en})' for p in m.phrases)
    lang = language_name(learner.explanation_language)
    real, their = (("phone call the learner wants to make about a letter from an office",
                    "phone call") if situation.letter else
                   ("appointment the learner has", "appointment"))
    lines = [
        f"Today's conversation: a rehearsal of a real {real} "
        f"({situation.name_de}, {situation.name_en}).",
        f"- Your role: {_form(m.role, tutor)} ({m.role.en}). The situation: "
        f"{m.situation.de} ({m.situation.en})",
        f'- Set the scene with exactly this one sentence: "{_opening(m, learner, tutor)}" '
        "Then go straight into your role.",
        '- In your role say "Sie" to them, friendly and calm, as people there do.',
        *(_ON_THE_PHONE if situation.letter else ()),
        f"- The learner should manage to say these three things: {phrases}. Give them a "
        "natural chance to say each one; never read the list out.",
        f"- What is checked about such {'a letter' if situation.letter else 'an appointment'}: "
        + " ".join(f.de for f in situation.facts),
        "- State nothing else as a fact: no other paper, fee, deadline, opening hours or "
        "rule. If they ask for one, answer as that person would, but without it, for "
        "example: \"Das steht alles auf diesem Blatt. Das gebe ich Ihnen mit.\"",
        "- Give no advice about rights, duties or money. For such a question, step out of "
        "your role for one sentence: the office itself or an advice centre answers that.",
        "- Ask for no real personal details; an invented answer is fine.",
    ]
    if situation.play:
        lines.append(f"- {situation.play}")
    lines += [
        "- How to help: speak slowly and simply. One short question at a time, then wait. "
        "When they are stuck, offer two answers to choose from. Praise briefly. No grammar "
        "lectures.",
        f"- {_MISSION_HELP.get(learner.level, _MISSION_HELP[CefrLevel.A2])}",
        f"- {_MISSION_LANGUAGE[learner.explanation_amount].format(lang=lang)}",
        "- Stay in your role until you are told that time is nearly up; then step out of it "
        "for one sentence that names something they did well, wish them luck for the real "
        f"{their}, and say goodbye.",
    ]
    return "\n".join(lines) + "\n"


_ON_THE_PHONE = (
    "- The two of you are on the phone. You don't have their letter in front of you: ask what "
    "it says, and never tell them what it says.",
    "- Ask once for the file number, and tell them to make one up, never to read out the real "
    "one. Say it back slowly.",
)


def _opening(m: Mission, learner: Learner, tutor: Tutor) -> str:
    text = _form(m.opening, tutor)
    if learner.address == Address.SIE:
        text = (text.replace("deinen Termin: Du bist", "Ihren Termin: Sie sind")
                .replace("deinen Anruf: Du rufst", "Ihren Anruf: Sie rufen")
                .replace("deinen Termin: Du triffst mich in deiner",
                         "Ihren Termin: Sie treffen mich in Ihrer")
                .replace("dein Vorstellungsgespräch", "Ihr Vorstellungsgespräch"))
    return text


def first_turn(situation: Situation, mission: Mission, learner: Learner, tutor: Tutor) -> str:
    who = learner.display_name or "the learner"
    greets = "answer the phone" if situation.letter else "greet them"
    return (f"Say hello to {who} in one short German phrase. Then set the scene with exactly "
            f'this sentence: "{_opening(mission, learner, tutor)}" Then, as the '
            f"{mission.role.en}, {greets} and ask what you can do for them, and wait for "
            "their answer.")


QUESTION = "Wie war der Termin?"
INTERVIEW_QUESTION = "Wie war das Vorstellungsgespräch?"
CALL_QUESTION = "Wie war der Anruf?"
_NOTHING_PRIVATE = ("Don't ask why they were there or about anything private, and give no "
                    "advice about rights.")


def asks(a: Appointment) -> str:
    """The question afterwards, in his words."""
    return INTERVIEW_QUESTION if a.situation_id == "vorstellungsgespraech" else QUESTION


def is_asked(said: str, a: Appointment) -> bool:
    """Whether his words are that question: he may put it his own way, but not without the
    appointment or its place in it ("Wie war es bei der Bank?")."""
    words = said.lower()
    place = a.situation.name_de.lower().removesuffix("praxis")  # "beim Arzt"
    return any(w in words for w in ("termin", "vorstellungsgespräch", place))


def question(a: Appointment, learner: Learner, now: datetime) -> str:
    """How he opens the first talk after the appointment."""
    if a.situation.letter:
        return (f"They wanted to phone an office {_when(a, learner, now)} about a letter; you two "
                f"may have rehearsed it. Open with the question '{CALL_QUESTION}' Then pause and "
                "listen. If they haven't phoned yet, that is fine: no pressure. React warmly to "
                "what they tell you and go on from there. Don't ask what the letter was about or "
                "about anything private, and give no advice about rights.")
    return (f"They had an appointment {_when(a, learner, now)} ({a.situation.name_en}) that you "
            f"two may have rehearsed. Open with the question '{asks(a)}' Then pause and listen. "
            f"React warmly to what they tell you and go on from there. {_NOTHING_PRIVATE}")


def has_asked(a: Appointment, learner: Learner, now: datetime) -> str:
    """The same where the two write: his first line has asked already."""
    return (f"They had an appointment {_when(a, learner, now)} ({a.situation.name_en}) that you "
            "two may have rehearsed, and your first line asks how it was. React warmly to what "
            f"they tell you and go on from there. {_NOTHING_PRIVATE}\n")


def to_come(a: Appointment, learner: Learner, now: datetime) -> str:
    """What he knows of the next one: the day and the kind of place, never the reason,
    which the app keeps for itself."""
    place = ", ".join(dict.fromkeys((a.situation.name_de, a.situation.name_en)))
    return (f"They have an appointment {_when(a, learner, now)} ({place}). Come to it once, where "
            "it fits, as when they speak of that day. They can rehearse it with you in the app, "
            'under "Termin üben". You don\'t know what it is about: never ask why they go there '
            "or about anything private, and give no advice about rights.\n")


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
