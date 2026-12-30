"""The learner asks aloud for slower German: "Kannst du langsamer sprechen?".

The button in the app's help tells the tutor to keep it up until the end (`SLOWER`,
app/brain/help.py). Asked aloud she slowed down for two minutes, and then was as fast as
before (138 words a minute, 111, 138 again; 2026-12-25). So he is told the same then: as a
silent note, because he is answering them at that moment.

Told so, she spoke 110 words a minute instead of 130, but only for about three minutes
(2026-12-26). So he hears it again every `STILL_AFTER` seconds, whether they asked aloud or
with the button, until they turn that off. In every call that has a brain, but not in an
exam."""

import re
from typing import TYPE_CHECKING

from app.brain.help import SLOWLY
from app.sessions.transcript import Turn

if TYPE_CHECKING:
    from app.brain.analyzer import Analysis
    from app.brain.session import LiveSessionBrain

ASKED_ALOUD = ("The learner has asked you to speak more slowly, and means it until the end of "
               f"this call. From your very next turn on, {SLOWLY} Don't mention this note.")

STILL = ("The learner has asked for slower German in this call and still needs it. Keep to it: "
         f"{SLOWLY} Don't mention this note.")

AGAIN_AFTER = 30.0  # seconds: asked again, he has got fast again
STILL_AFTER = 150.0
_APART = 20.0  # from any other note
MOST = 3

_A_BIT = r"(?:bitte |etwas |ein bisschen |ein wenig |ganz |noch |mal |viel )*"
_SLOWLY = rf"{_A_BIT}langsam(?:er)?\b"
_REQUEST = re.compile(
    rf"\b(?:kannst|könntest|können|könnten) (?:du|sie) (?:(?:das|es|mir) )?{_SLOWLY}|"
    rf"\b(?:sprich|rede|sprechen sie|reden sie|sag|sagen sie) (?:(?:das|es|mir) )?{_SLOWLY}|"
    rf"\b(?:bitte|noch ?(?:ein)?mal),? {_SLOWLY}|^\W*langsam(?:er)?\W*(?:bitte)?\W*$|"
    r"\b(?:du|sie) (?:sprichst|redest|sprechen|reden) (?:\w+ ){0,2}zu schnell\b|"
    r"\bdas (?:ist|war|geht) (?:\w+ ){0,3}zu schnell\b|^\W*(?:bitte )?nicht so schnell\b|"
    r"\b(?:can|could) you (?:\w+ ){0,4}(?:slow(?:er|ly)|slow down)\b|"
    r"\b(?:speak|talk|say (?:it|that)) (?:\w+ ){0,2}slow(?:er|ly)\b|"
    r"\byou (?:\w+ )?(?:speak|talk|speaking|talking) (?:\w+ )?too fast\b", re.IGNORECASE)
_SOMETHING_ELSE = re.compile(
    r"\b(?:nicht|zu|not|too) (?:so )?(?:langsam|slow)|\blangsam(?:er)? (?:fahren|gehen|laufen|essen|"
    r"arbeiten|machen)\b", re.IGNORECASE)
_OFFER = re.compile(r"\blangsam(?:er)?\b[^.!?]*\?", re.IGNORECASE)
_YES = re.compile(r"^\W*(?:ja|gern|bitte|yes)\b", re.IGNORECASE)


def asks_for_slower(said: str, before: str = "") -> bool:
    """`before`: what the tutor said just before; a "Ja" to his offer is asking, too."""
    return (any(_REQUEST.search(s) and not _SOMETHING_ELSE.search(s)
                for s in re.split(r"[.!?]+\s*", said))
            or _OFFER.search(before) is not None and _YES.search(said) is not None)


class SlowerPlease:
    """One call's (a `BrainPart`, app/live/extras.py)."""

    def __init__(self) -> None:
        self.brain: LiveSessionBrain | None = None
        self._told_at: list[float] = []
        self._due = False
        self._slow_since: float | None = None  # when he heard of it last, however they asked

    def attach(self, brain: "LiveSessionBrain") -> None:
        self.brain = None if brain.call.mode == "exam" else brain

    def heard(self, raw: str) -> None:
        brain = self.brain
        if brain is None:
            return
        if (self._slow_since is not None and brain.clock() - self._slow_since >= STILL_AFTER
                and brain.may_note(_APART)):
            self._slow_since = brain.clock()
            brain.note_to_tutor(STILL, "slower")
        if '_transcript.delta"' not in raw:
            return
        if '"session.input_transcript.delta"' in raw and not self._due and self._may():
            said, turns, seq = brain.question()
            self._due = asks_for_slower(said, _before(turns, seq))
        # (While something is looked up, a note would cancel his "Moment".)
        if self._due and brain.may_note(0):
            self._due = False
            self._slow_since = brain.clock()
            self._told_at.append(self._slow_since)
            brain.note_to_tutor(ASKED_ALOUD, "slower")

    def on_app(self, event: dict) -> None:
        """The button (app/brain/help.py), which tells him by itself."""
        if self.brain is not None and event.get("want") == "pace":
            self._slow_since = self.brain.clock() if event.get("on") is True else None

    def analysed(self, a: "Analysis") -> "Analysis":
        return a

    def _may(self) -> bool:
        told = self._told_at
        return not told or (len(told) < MOST and self.brain.clock() - told[-1] >= AGAIN_AFTER)


def _before(turns: list[Turn], seq: int | None) -> str:
    his = [t.text for t in turns if t.speaker == "tutor" and seq is not None and t.seq < seq]
    return his[-1] if his else ""
