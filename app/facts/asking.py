"""The tutor opens a conversation with a question about one fact. It counts as asked
once he has spoken and they have said something: hanging up at once doesn't lose
it, and after that he never asks again, whatever they answered."""

import json
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from app.facts.repository import FactRepository

if TYPE_CHECKING:
    from app.brain.analyzer import Analysis
    from app.brain.session import LiveSessionBrain

_LEARNER = '"session.input_transcript.delta"'
_TUTOR = '"session.output_transcript.delta"'


class Asking:
    """A `BrainPart` (app/live/extras.py). `on_asked`, `on_answered`: what a feature
    counts of it."""

    def __init__(self, learner_id: UUID, fact_id: UUID, facts: FactRepository,
                 now: Callable[[], datetime],
                 is_asked: Callable[[str], bool] = bool,
                 on_asked: Callable[[], None] = lambda: None,
                 on_answered: Callable[[], None] = lambda: None) -> None:
        self._learner_id, self._fact_id, self._facts, self._now = learner_id, fact_id, facts, now
        self._is_asked = is_asked
        self._on_asked, self._on_answered = on_asked, on_answered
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
                if self._is_asked(self._said):
                    self._asked = True
                    self._on_asked()
            return
        if _LEARNER in raw and self._brain is not None:
            self._answered = True
            self._on_answered()
            self._brain.tasks.spawn(
                self._facts.asked(self._learner_id, self._fact_id, self._now()),
                "a fact was asked about")

    def on_app(self, event: dict) -> None: ...

    def analysed(self, a: "Analysis") -> "Analysis":
        return a
