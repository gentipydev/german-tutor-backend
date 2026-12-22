"""The calls running in this process: one for each learner at most.

A learner who starts another call has put the other phone down, or their
connection broke: the newer call wins, and the older one is hung up here
(app/live/relay.py), so that calls started together can't each have the
week's minutes. The database is told in the same step (`CallLog.open`), and
that is how a call in another process hears of it (app/sessions/recorder.py).
This process knows its own also while the database is away."""

import asyncio
from uuid import UUID
from weakref import WeakValueDictionary


class RunningCalls:
    def __init__(self) -> None:
        self._replaced: dict[UUID, asyncio.Event] = {}
        self._turns: WeakValueDictionary[UUID, asyncio.Lock] = WeakValueDictionary()

    def turn(self, learner_id: UUID) -> asyncio.Lock:
        """Held while a call of the learner's starts: the next one waits, without
        a database connection of its own."""
        return self._turns.setdefault(learner_id, asyncio.Lock())

    def began(self, learner_id: UUID) -> asyncio.Event:
        """A call starts, and the one before it is hung up. The event returned
        is set when the same happens to this one."""
        before = self._replaced.get(learner_id)
        if before is not None:
            before.set()
        mine = self._replaced[learner_id] = asyncio.Event()
        return mine

    def ended(self, learner_id: UUID, mine: asyncio.Event) -> None:
        if self._replaced.get(learner_id) is mine:
            del self._replaced[learner_id]


_running = RunningCalls()


def get_running_calls() -> RunningCalls:
    return _running
