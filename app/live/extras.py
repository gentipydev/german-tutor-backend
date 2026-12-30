"""What a feature adds to a conversation, in one place for each feature.

A feature that needs something of its own in a call brings one `Extra`: records
to load before it starts, lines in the tutor's instructions, his first question,
work while the call runs, work once its review is done. It is named in
app/live/registered.py, and nothing else in the call's code has to know about it.
While the feature is switched off (app/core/features.py, by the same name), a
conversation starts as if it weren't there.

Each hook is optional, and none can stop a conversation: one that fails or takes
too long counts as not there."""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, ClassVar, Protocol, TypeVar

from app.learners.schemas import History, Learner
from app.live.call import CallSpec, Play
from app.tutor.registry import Tutor

if TYPE_CHECKING:
    from app.brain.analyzer import Analysis
    from app.brain.repository import ReviewResult, SessionForReview
    from app.brain.session import LiveSessionBrain
    from app.chat.models import Line

log = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass(frozen=True)
class Moment:
    """What an extra may look at as a conversation starts."""

    learner: Learner
    history: History
    memory: object
    call: CallSpec
    tutor: Tutor
    now: datetime
    # His first line, where the two write (app/chat/) and have begun already.
    began: "Line | None" = None

    def brought(self, extra: "Extra") -> object:
        """What the extra's `load` gave; None: nothing, or too late."""
        return self.call.brought.get(extra.name)


class BrainPart(Protocol):
    """Work of an extra's while the call runs. Every method is cheap and never
    blocks: longer work goes through `brain.tasks`."""

    def attach(self, brain: "LiveSessionBrain") -> None: ...
    def heard(self, raw: str) -> None:
        """Every text frame GPT-Live sends."""
    def on_app(self, event: dict) -> None:
        """An event the app sent for us (`FOR_US` in app/live/relay.py)."""
    def analysed(self, a: "Analysis") -> "Analysis":
        """An exchange was analysed; what counts of it from here on."""


class Extra:
    name: ClassVar[str]
    # Its `section` says something of the learner's life that they can delete: no stored
    # prompt keeps it (`CallSpec.not_kept`), and where the two write it is read anew for
    # each message (app/chat/answers.py).
    private: ClassVar[bool] = False

    async def load(self, learner: Learner, item: str | None) -> object:
        """Its records, read beside the learner's own (at most 2 s). `item`: what
        the app asked this extra to play, by its id; None: a usual conversation."""
        return None

    def play(self, m: Moment, item: str | None) -> Play | None:
        """The conversation the app asked it for; None: it has none, and the
        usual one starts."""
        return None

    def section(self, m: Moment) -> str:
        """Lines for the tutor's instructions; empty: none this time."""
        return ""

    def opening(self, m: Moment) -> str | None:
        """What the tutor asks first. Only one can: the first of those registered
        that has something to ask."""
        return None

    def first_line(self, m: Moment) -> str | None:
        """The same where the two write (app/chat/): what he has written when no
        conversation is open, word for word. No model is asked for it."""
        return None

    async def answered(self, m: Moment) -> None:
        """They have written back to that line, and it is stored."""

    def part(self, m: Moment) -> BrainPart | None:
        return None

    async def after(self, session: "SessionForReview", result: "ReviewResult") -> None:
        """The review is written. Its own model call, its own table; what
        fails here fails alone."""


Extras = Sequence[Extra]


def get_extras() -> Extras:
    from app.live.registered import EXTRAS  # (which imports this file)

    return EXTRAS


def safely(what: str, do: Callable[[], T], otherwise: T) -> T:
    try:
        return do()
    except Exception:
        log.warning("%s failed; going on without", what, exc_info=True)
        return otherwise
