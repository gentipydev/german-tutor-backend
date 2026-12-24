"""A reminder for the tutor, so that he forgets nothing he is to do once in a talk.

Two things stand in his instructions and get lost in a good conversation: to mention
an exam that is close, and to offer the next call. The suite (scripts/suite.py) heard
him mention the exam in none of five talks. So he gets a silent note
(`session.thinking.append`) at the moment when it is time, and only for what he hasn't
done:

- the exam: once the learner has spoken a few times, and once more later if he still
  hasn't. Not if the learner has brought it up, nor if the notes from last time are
  about it already;
- the next call: when the learner begins to say goodbye. (The end of a call's time has
  a note of its own, `OFFER_CALL` in app/live/guard.py.)

Rules only, no model. A note says what is open, never "say this now": he finishes his
thought first. None in a role play. It is an extra of its own, `reminder`
(app/core/features.py)."""

import logging
import re
from dataclasses import dataclass
from datetime import UTC
from typing import TYPE_CHECKING

from app.brain.base import thinking
from app.live.extras import Extra, Moment
from app.sessions.transcript import Turn
from app.tutor.persona import exam_is, exam_soon

if TYPE_CHECKING:
    from app.brain.analyzer import Analysis
    from app.brain.session import LiveSessionBrain

log = logging.getLogger(__name__)

# How anybody brings an exam up, in German or English.
_EXAM = re.compile(
    r"\bprüfung|\bexam(?:s|en|ens)?\b|\b(?:dtz|goethe|telc|testdaf|ösd|dsh)\b|"
    r"\b(?:deutsch|sprach|b1|b2|c1)-?test\b|\bzertifikat", re.IGNORECASE)
# He offers another call, or says when it is.
_NEXT = re.compile(
    r"\banruf|\bruf\w* (?:\w+ ){0,4}an\b|\btelefonier|\bnächste[nrs]? (?:gespräch|call)|"
    r"\bwieder (?:sprechen|hören|reden|treffen)", re.IGNORECASE)
# The learner is about to go. A plain "Tschüss" isn't in it: then it is too late.
_LEAVING = re.compile(
    r"\bmuss (?:\w+ ){0,3}(?:los|gehen|weg|aufhören|schluss machen)\b|\bbis (?:bald|morgen|"
    r"dann|später|zum nächsten)\b|\bschluss für heute\b|\b(?:gespräch|es) war (?:\w+ )?"
    r"(?:schön|nett|gut|toll)\b|\bi (?:have|need) to go\b", re.IGNORECASE)


@dataclass(frozen=True)
class ReminderRules:
    exam_after: int = 4  # times the learner has spoken
    exam_again_after: int = 4  # ... more, if he still hasn't
    exam_most: int = 2
    call_after: int = 4  # no offer after a talk of two sentences


def exam_note(when: str) -> str:
    return (
        f"You haven't mentioned the learner's exam yet. It is {when}. When your next "
        "thought is finished, ask one short, friendly question about it, for example how "
        "the preparation is going. Then leave it unless they want to talk about it.")


NEXT_CALL = (
    "The learner is about to say goodbye, and you haven't offered your next call yet. "
    "Before you say goodbye yourself, offer once to call them again and ask which day "
    "and time suits them. If they don't want to, say goodbye warmly.")


class Reminder:
    """One call's reminders (a `BrainPart`, app/live/extras.py)."""

    def __init__(self, exam: str | None, next_call: bool,
                 rules: ReminderRules = ReminderRules()) -> None:
        self.exam = exam  # when it is; None: nothing to be reminded of
        self.next_call = next_call
        self.rules = rules
        self.brain: LiveSessionBrain | None = None
        self.sent: list[str] = []
        self._exam_sent_at: list[int] = []  # how often they had spoken

    def attach(self, brain: "LiveSessionBrain") -> None:
        self.brain = brain

    def heard(self, raw: str) -> None:
        if self.brain is None or not (self.exam or self.next_call):
            return
        if '_transcript.delta"' not in raw:
            return
        turns = self.brain.recent()
        if turns:
            self._look(turns, theirs='"session.input_transcript.delta"' in raw)

    def on_app(self, event: dict) -> None: ...

    def analysed(self, a: "Analysis") -> "Analysis":
        return a

    def _look(self, turns: list[Turn], theirs: bool) -> None:
        now = turns[-1]
        if self.exam and _EXAM.search(now.text):
            self.exam = None  # one of them has brought it up
        if self.next_call and now.speaker == "tutor" and _NEXT.search(now.text):
            self.next_call = False
        # (While something is looked up a note would cancel his "Moment".)
        if self.brain.desk is None or self.brain.desk.busy:
            return
        spoken = sum(t.speaker == "learner" for t in self.brain.turns) + (
            now.speaker == "learner" and now not in self.brain.turns)
        if self.next_call and theirs and spoken > self.rules.call_after and (
                _LEAVING.search(now.text)):
            self.next_call = False
            self.exam = None  # too late for that
            self._remind(NEXT_CALL)
        elif self.exam and not theirs and spoken >= self._exam_due():
            self._exam_sent_at.append(spoken)
            self._remind(exam_note(self.exam))
            if len(self._exam_sent_at) >= self.rules.exam_most:
                self.exam = None

    def _exam_due(self) -> int:
        if not self._exam_sent_at:
            return self.rules.exam_after
        return self._exam_sent_at[-1] + self.rules.exam_again_after

    def _remind(self, text: str) -> None:
        self.sent.append(text)
        self.brain.tasks.spawn(self.brain.to_tutor(thinking(None, text)), "reminder")


class ReminderExtra(Extra):
    name = "reminder"

    def part(self, m: Moment) -> Reminder | None:
        if m.call.scripted:
            return None
        today = m.now.astimezone(UTC).date()
        exam = exam_is(m.learner, today) if exam_soon(m.learner, today) else None
        if exam and _EXAM.search(m.history.last_notes or ""):
            exam = None
        next_call = "call" in m.call.can and m.history.offer_call
        return Reminder(exam, next_call) if exam or next_call else None
