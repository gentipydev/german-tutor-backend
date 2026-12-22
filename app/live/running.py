"""The calls running in this process: one for each learner at most.

A learner who starts another call has put the other phone down, or their
connection broke: the newer call wins, and the older one is hung up here
(app/live/relay.py), so that calls started together can't each have the
week's minutes. The database is told in the same step (`CallLog.open`), and
that is how a call in another process hears of it (app/sessions/recorder.py).
This process knows its own also while the database is away.

A phone that comes back finds its call here (app/live/line.py); an account that
is deleted and a server that stops end theirs here."""

import asyncio
from typing import NamedTuple
from uuid import UUID
from weakref import WeakValueDictionary

from app.live.line import Line


class _Call(NamedTuple):
    line: Line
    replaced: asyncio.Event


class RunningCalls:
    def __init__(self) -> None:
        self._calls: dict[UUID, _Call] = {}
        self._turns: WeakValueDictionary[UUID, asyncio.Lock] = WeakValueDictionary()
        self._deleted: set[UUID] = set()

    def turn(self, learner_id: UUID) -> asyncio.Lock:
        """Held while a call of the learner's starts: the next one waits, without
        a database connection of its own."""
        return self._turns.setdefault(learner_id, asyncio.Lock())

    def began(self, learner_id: UUID, line: Line) -> asyncio.Event:
        """A call starts, and the one before it is hung up. The event returned
        is set when the same happens to this one."""
        before = self._calls.get(learner_id)
        if before is not None:
            before.replaced.set()
        mine = self._calls[learner_id] = _Call(line, asyncio.Event())
        if learner_id in self._deleted:  # while this call was being set up
            line.hang_up()
        return mine.replaced

    def ended(self, learner_id: UUID, mine: asyncio.Event) -> None:
        call = self._calls.get(learner_id)
        if call is not None and call.replaced is mine:
            del self._calls[learner_id]

    def find(self, learner_id: UUID, line_id: str) -> Line | None:
        """The call a phone comes back to."""
        call = self._calls.get(learner_id)
        return call.line if call is not None and call.line.id == line_id else None

    def hang_up(self, learner_id: UUID) -> None:
        """They deleted their account: ends their call, if one is running."""
        self._deleted.add(learner_id)
        if (call := self._calls.get(learner_id)) is not None:
            call.line.hang_up()

    def stop(self) -> None:
        """This server stops: no call waits for a phone any more."""
        for call in self._calls.values():
            call.line.stop()


_running = RunningCalls()


def get_running_calls() -> RunningCalls:
    return _running
