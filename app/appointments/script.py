"""What the tutor is told: how he plays the learner's own appointment, and how
he asks about it afterwards.

A rehearsal is a role play like a unit's Sprechzeit (app/tutor/persona.py), with
two differences. At an office people say "Sie", so in his role he does too. And
he knows the few facts that are checked and says nothing else as one: what a
real clerk would know, he hasn't read."""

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
    lines = [
        "Today's conversation: a rehearsal of a real appointment the learner has "
        f"({situation.name_de}, {situation.name_en}).",
        f"- Your role: {_form(m.role, tutor)} ({m.role.en}). The situation: "
        f"{m.situation.de} ({m.situation.en})",
        f'- Set the scene with exactly this one sentence: "{_opening(m, learner, tutor)}" '
        "Then go straight into your role.",
        '- In your role say "Sie" to them, friendly and calm, as people there do.',
        f"- The learner should manage to say these three things: {phrases}. Give them a "
        "natural chance to say each one; never read the list out.",
        "- What is checked about such an appointment: "
        + " ".join(f.de for f in situation.facts),
        "- State nothing else as a fact: no other paper, fee, deadline, opening hours or "
        "rule. If they ask for one, say in your role that it is in their letter or that "
        "the place itself tells them.",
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
        "appointment, and say goodbye.",
    ]
    return "\n".join(lines) + "\n"


def _opening(m: Mission, learner: Learner, tutor: Tutor) -> str:
    text = _form(m.opening, tutor)
    if learner.address == Address.SIE:
        text = (text.replace("deinen Termin: Du bist", "Ihren Termin: Sie sind")
                .replace("deinen Termin: Du triffst mich in deiner",
                         "Ihren Termin: Sie treffen mich in Ihrer")
                .replace("dein Vorstellungsgespräch", "Ihr Vorstellungsgespräch"))
    return text


def first_turn(mission: Mission, learner: Learner, tutor: Tutor) -> str:
    who = learner.display_name or "the learner"
    return (f"Say hello to {who} in one short German phrase. Then set the scene with exactly "
            f'this sentence: "{_opening(mission, learner, tutor)}" Then, as the '
            f"{mission.role.en}, greet them and ask what you can do for them, and wait for "
            "their answer.")


QUESTION = "Wie war der Termin?"
INTERVIEW_QUESTION = "Wie war das Vorstellungsgespräch?"


def question(a: Appointment, learner: Learner, now: datetime) -> str:
    """How he opens the first talk after the appointment."""
    asks = INTERVIEW_QUESTION if a.situation_id == "vorstellungsgespraech" else QUESTION
    return (f"They had an appointment {_when(a, learner, now)} ({a.situation.name_en}) that you "
            f"two may have rehearsed. Open with the question '{asks}' Then pause and listen. "
            "React warmly to what they tell you and go on from there. Don't ask why they were "
            "there or about anything private, and give no advice about rights.")


def _when(a: Appointment, learner: Learner, now: datetime) -> str:
    """On the learner's own clock."""
    zone = clock_of(learner) or UTC
    there, here = a.at.astimezone(zone), now.astimezone(zone)
    days = (here.date() - there.date()).days
    return {0: "today", 1: "yesterday"}.get(days, f"on {there:%A}" if days < 7
                                            else f"{days} days ago")
