"""The learner's own appointment in a conversation (app/live/extras.py):

- **the rehearsal**: the app asks for it with `?play=appointments&item=<id>&round=2`.
  A role play like a unit's Sprechzeit, stored with the mode `mission`; its
  result says which of the three sentences they used (their numbers, never their
  words: app/appointments/kept.py), which round it was, and whose rehearsal
  (`appointment`). `tutor_sessions.topic_id` stays empty: there is no topic. An app that
  can show whom the learner plays (`can=scene`) is told as the call starts
  (`call.scene`); for any other he asks for no name.
- **the question afterwards**: the first free conversation once the appointment
  is over opens with "Wie war der Termin?" (a call about a letter: "Wie war der
  Anruf?"). Asked once, whatever they answer; it counts as asked when his words were
  the question and they have said something, so hanging up at once, cutting in on his
  "Hallo", or a question of the tutor's that comes first (the call the two agreed on),
  doesn't lose it. Where the two write (app/chat/), his first line asks it, and it
  counts as asked with their first message back;
- **the ones to come**, the next appointment and the next call about a letter: he knows
  the day, the time and the kind of place, in a call and in writing, and of a letter
  only the day of the call. The app says so ("Nico merkt sich den Tag und den Ort, nicht
  den Grund", "… nur den Tag, nicht, was im Brief steht")."""

import logging
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from app.appointments.kept import all_said, begun, result_kept
from app.appointments.models import Appointment
from app.appointments.personal import Wordings, get_wordings
from app.appointments.repository import AppointmentRepository, get_appointments
from app.appointments.script import (
    REAL,
    ROUNDS,
    SETTLE,
    SLOWLY,
    asks,
    easier,
    first_turn,
    has_asked,
    is_asked,
    question,
    rehearsal,
    step_out,
    surprising,
    to_come,
)
from app.appointments.situations import PEOPLE, SURPRISES, Person, Situation, Surprise, played
from app.facts.asking import Asking, asked_first
from app.facts.repository import FactRepository, get_facts
from app.learners.schemas import Learner
from app.live.call import Play, Scene
from app.live.extras import BrainPart, Extra, Moment
from app.numbers.events import note

log = logging.getLogger(__name__)


@dataclass
class Found:
    """What `load` brought for one conversation."""

    to_play: Appointment | None = None
    # Over, and not asked about yet.
    to_ask: Appointment | None = None
    # He opens with it: written as his first turn is made.
    asks: bool = False
    # Asked about already.
    asked: tuple[Appointment, ...] = ()
    # The next appointment and the next call, the sooner one first.
    to_come: tuple[Appointment, ...] = ()


class AppointmentsExtra(Extra):
    name = "appointments"
    private = True

    def __init__(self, appointments: Callable[[], AppointmentRepository] = get_appointments,
                 facts: Callable[[], FactRepository] = get_facts,
                 wordings: Callable[[], Wordings] = get_wordings,
                 now: Callable[[], datetime] = lambda: datetime.now(UTC),
                 one_of: Callable[[Sequence[Surprise]], Surprise] = random.choice) -> None:
        self._appointments, self._facts = appointments, facts
        self._wordings, self._now, self._one_of = wordings, now, one_of

    async def load(self, learner: Learner, item: str | None) -> Found:
        now = self._now()
        theirs = await self._appointments().of(learner.id, now)
        if item is not None:
            return Found(to_play=next((a for a in theirs if str(a.id) == item.lower()), None))
        over = [a for a in theirs if a.over_at <= now and a.fact.asked_at is None]
        ahead = {}
        for a in theirs:  # (the sooner first)
            if a.over_at > now:
                ahead.setdefault(a.situation.letter, a)
        return Found(to_ask=over[-1] if over else None,  # the latest
                     asked=tuple(a for a in theirs if a.fact.asked_at is not None),
                     to_come=tuple(ahead.values()))

    def play(self, m: Moment, item: str | None) -> Play | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_play is None:
            return None
        a = found.to_play
        own = a.mission or self._wordings().get(a.id)
        reason = played(a.situation_id, own)
        mission = own or reason.mission
        round = m.call.round if m.call.round in ROUNDS else SLOWLY
        # (Another one in the next round: there are more of them than rounds.)
        person = PEOPLE[(a.id.int + round) % len(PEOPLE)] if "scene" in m.call.can else None
        surprises = [s for s in SURPRISES if s.is_for(reason)] if round == REAL else []
        surprise = self._one_of(surprises) if surprises else None
        scene = Scene(all_said(mission), SETTLE, step_out(reason, m.learner), easier(round),
                      surprising(surprise, reason, m.tutor) if surprise else None)

        def result(turns: list[str], seconds: float) -> dict:
            made = result_kept(a.id, a.situation, mission, turns, seconds, round=round,
                               over=scene.over)
            if made["done"]:
                note(m.learner.id, "appointment.rehearsed", used=len(made["used"]), round=round,
                     letter=a.situation.letter)
            return made

        return Play("mission",
                    rehearsal(reason, mission, m.learner, m.tutor, round=round, person=person),
                    first_turn(reason, m.learner, m.tutor), result=result, private=True,
                    begun=begun(a.id, a.situation, round), scene=scene,
                    tells=_shown(person, round, reason) if person else None)

    def section(self, m: Moment) -> str:
        found = m.brought(self)
        if not isinstance(found, Found):
            return ""
        lines = ""
        if m.call.mode == "text":  # (in a call his first turn says it)
            asked = found.to_ask if found.asks else _first(m, found)
            if asked is not None:
                lines = has_asked(asked, m.learner, m.now)
        if found.to_come:
            lines += to_come(found.to_come, m.learner, m.now)
        return lines

    def opening(self, m: Moment) -> str | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None:
            return None
        found.asks = True
        return question(found.to_ask, m.learner, m.now)

    def first_line(self, m: Moment) -> str | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None:
            return None
        found.asks = True
        return asks(found.to_ask)

    async def answered(self, m: Moment) -> None:
        found = m.brought(self)
        if isinstance(found, Found) and found.asks:
            now, letter = self._now(), found.to_ask.situation.letter
            note(m.learner.id, "appointment.asked", letter=letter)
            note(m.learner.id, "appointment.answered", days=(now - found.to_ask.at).days,
                 letter=letter)
            await self._facts().asked(m.learner.id, found.to_ask.fact.id, now)

    def part(self, m: Moment) -> BrainPart | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None or not found.asks:
            return None
        a, me = found.to_ask, m.learner.id
        letter = a.situation.letter
        return Asking(
            me, a.fact.id, self._facts(), self._now, lambda said: is_asked(said, a),
            lambda: note(me, "appointment.asked", letter=letter),
            lambda: note(me, "appointment.answered", days=(self._now() - a.at).days,
                         letter=letter))


def _shown(person: Person, round: int, s: Situation) -> dict:
    """What the app is told about whom the learner plays: what can be asked for there."""
    shown = {"first": person.first, "family": person.family, "born": person.born,
             "address": person.address, "phone": person.phone}
    if s.letter:
        shown["file"] = person.file
    if s.id == "kita":
        shown |= {"child": person.child, "child_age": person.child_age}
    return {"type": "call.scene", "round": round, "person": shown}


def _first(m: Moment, found: Found) -> Appointment | None:
    """The one his first line of a conversation in writing asked about."""
    fact = asked_first(m.began, ((a.fact, asks(a)) for a in found.asked))
    return next((a for a in found.asked if a.fact is fact), None)
