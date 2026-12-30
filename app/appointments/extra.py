"""The learner's own appointment in a conversation (app/live/extras.py):

- **the rehearsal**: the app asks for it with `?play=appointments&item=<id>`.
  A role play like a unit's Sprechzeit, stored with the mode `mission`; its
  result says which of the three sentences they used (their numbers, never their
  words: app/appointments/kept.py), and whose rehearsal it was (`appointment`).
  `tutor_sessions.topic_id` stays empty: there is no topic.
- **the question afterwards**: the first free conversation once the appointment
  is over opens with "Wie war der Termin?". Asked once, whatever they answer; it
  counts as asked when his words were the question and they have said something, so
  hanging up at once, cutting in on his "Hallo", or a question of the tutor's that
  comes first (the call the two agreed on), doesn't lose it. Where the two write (app/chat/), his first line asks it, and it counts
  as asked with their first message back;
- **the one to come**: he knows its day, its time and the kind of place, in a call and
  in writing. The app says so ("Nico merkt sich den Tag und den Ort, nicht den
  Grund")."""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from app.appointments.kept import result_kept
from app.appointments.models import Appointment
from app.appointments.personal import Wordings, get_wordings
from app.appointments.repository import AppointmentRepository, get_appointments
from app.appointments.script import (
    asks,
    first_turn,
    has_asked,
    is_asked,
    question,
    rehearsal,
    to_come,
)
from app.facts.repository import FactRepository, get_facts
from app.learners.schemas import Learner
from app.live.call import Play
from app.live.extras import BrainPart, Extra, Moment
from app.numbers.events import note

if TYPE_CHECKING:
    from app.brain.analyzer import Analysis
    from app.brain.session import LiveSessionBrain

log = logging.getLogger(__name__)

_LEARNER = '"session.input_transcript.delta"'
_TUTOR = '"session.output_transcript.delta"'


@dataclass
class Found:
    """What `load` brought for one conversation."""

    to_play: Appointment | None = None
    # Over, and not asked about yet.
    to_ask: Appointment | None = None
    # He opens with it: written as his first turn is made.
    asks: bool = False
    to_come: Appointment | None = None


class AppointmentsExtra(Extra):
    name = "appointments"

    def __init__(self, appointments: Callable[[], AppointmentRepository] = get_appointments,
                 facts: Callable[[], FactRepository] = get_facts,
                 wordings: Callable[[], Wordings] = get_wordings,
                 now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._appointments, self._facts = appointments, facts
        self._wordings, self._now = wordings, now

    async def load(self, learner: Learner, item: str | None) -> Found:
        now = self._now()
        theirs = await self._appointments().of(learner.id, now)
        if item is not None:
            return Found(to_play=next((a for a in theirs if str(a.id) == item.lower()), None))
        over = [a for a in theirs if a.over_at <= now and a.fact.asked_at is None]
        return Found(to_ask=over[-1] if over else None,  # the latest
                     to_come=next((a for a in theirs if a.over_at > now), None))

    def play(self, m: Moment, item: str | None) -> Play | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_play is None:
            return None
        a = found.to_play
        mission = a.mission or self._wordings().get(a.id) or a.situation.mission

        def result(turns: list[str], seconds: float) -> dict:
            made = result_kept(a.id, mission, turns, seconds)
            if made["done"]:
                note(m.learner.id, "appointment.rehearsed", used=len(made["used"]))
            return made

        return Play("mission", rehearsal(a.situation, mission, m.learner, m.tutor),
                    first_turn(mission, m.learner, m.tutor), result=result, private=True)

    def section(self, m: Moment) -> str:
        found = m.brought(self)
        if not isinstance(found, Found):
            return ""
        lines = ""
        if found.asks and m.call.mode == "text":  # (in a call his first turn says it)
            lines = has_asked(found.to_ask, m.learner, m.now)
        if found.to_come is not None:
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
            now = self._now()
            note(m.learner.id, "appointment.asked")
            note(m.learner.id, "appointment.answered", days=(now - found.to_ask.at).days)
            await self._facts().asked(m.learner.id, found.to_ask.fact.id, now)

    def part(self, m: Moment) -> BrainPart | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None or not found.asks:
            return None
        return Asking(m.learner.id, found.to_ask, self._facts(), self._now)


class Asking:
    """Hears that he asked and that they said something: then it is asked about,
    for good."""

    def __init__(self, learner_id: UUID, a: Appointment, facts: FactRepository,
                 now: Callable[[], datetime]) -> None:
        self._learner_id, self._a, self._facts, self._now = learner_id, a, facts, now
        self._brain: LiveSessionBrain | None = None
        self._asked = self._answered = False
        self._said = ""  # the last of his words; they come in pieces

    def attach(self, brain: "LiveSessionBrain") -> None:
        self._brain = brain

    def heard(self, raw: str) -> None:
        if self._answered:
            return
        if not self._asked:
            if _TUTOR in raw:
                self._said = (self._said + (json.loads(raw).get("delta") or ""))[-80:]
                if is_asked(self._said, self._a):
                    self._asked = True
                    note(self._learner_id, "appointment.asked")
            return
        if _LEARNER in raw and self._brain is not None:
            self._answered = True
            now = self._now()
            note(self._learner_id, "appointment.answered", days=(now - self._a.at).days)
            self._brain.tasks.spawn(
                self._facts.asked(self._learner_id, self._a.fact.id, now),
                "the appointment was asked about")

    def on_app(self, event: dict) -> None: ...

    def analysed(self, a: "Analysis") -> "Analysis":
        return a
