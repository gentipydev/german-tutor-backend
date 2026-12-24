"""The learner's own appointment in a conversation (app/live/extras.py):

- **the rehearsal**: the app asks for it with `?play=appointments&item=<id>`.
  A role play like a unit's Sprechzeit, stored with the mode `mission`; its
  result says which of the three sentences they used (their numbers, never their
  words: app/appointments/kept.py), and whose rehearsal it was (`appointment`).
  `tutor_sessions.topic_id` stays empty: there is no topic.
- **the question afterwards**: the first free conversation once the appointment
  is over opens with "Wie war der Termin?" (a call about a letter: "Wie war der
  Anruf?"). Asked once, whatever they answer; it
  counts as asked when they have said something, so hanging up at once, or a
  question of the tutor's that comes first (the call the two agreed on), doesn't
  lose it."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.appointments.kept import result_kept
from app.appointments.models import Appointment
from app.appointments.personal import Wordings, get_wordings
from app.appointments.repository import AppointmentRepository, get_appointments
from app.appointments.script import first_turn, question, rehearsal
from app.facts.asking import Asking
from app.facts.repository import FactRepository, get_facts
from app.learners.schemas import Learner
from app.live.call import Play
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
        return Found(to_ask=over[-1] if over else None)  # the latest

    def play(self, m: Moment, item: str | None) -> Play | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_play is None:
            return None
        a = found.to_play
        mission = a.mission or self._wordings().get(a.id) or a.situation.mission

        def result(turns: list[str], seconds: float) -> dict:
            made = result_kept(a.id, a.situation, mission, turns, seconds)
            if made["done"]:
                note(m.learner.id, "appointment.rehearsed", used=len(made["used"]),
                     letter=a.situation.letter)
            return made

        return Play("mission", rehearsal(a.situation, mission, m.learner, m.tutor),
                    first_turn(a.situation, mission, m.learner, m.tutor), result=result)

    def opening(self, m: Moment) -> str | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None:
            return None
        found.asks = True
        return question(found.to_ask, m.learner, m.now)

    def part(self, m: Moment) -> BrainPart | None:
        found = m.brought(self)
        if not isinstance(found, Found) or found.to_ask is None or not found.asks:
            return None
        a, me = found.to_ask, m.learner.id
        letter = a.situation.letter
        return Asking(
            me, a.fact.id, self._facts(), self._now,
            lambda: note(me, "appointment.asked", letter=letter),
            lambda: note(me, "appointment.answered", days=(self._now() - a.at).days,
                         letter=letter))
