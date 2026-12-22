"""The phone's end of a running call, which outlives its connections.

A phone that leaves the Wi-Fi loses its connection in the middle of a
sentence, and the call used to end with it. The relay talks to a `Line`
instead: when one connection breaks, the phone comes back with the next one
(`/v1/live?resume=<id>`) to the same GPT-Live session, guard and recorder.

Only an app that said it can come back (`?can_resume=1`) is waited for, and
only when it didn't hang up itself (`session.close`)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import suppress
from typing import Any
from uuid import UUID, uuid4

from fastapi import WebSocket, WebSocketDisconnect, status

log = logging.getLogger(__name__)

# What a send or a close raises once the phone has gone: no error of ours.
GONE = (WebSocketDisconnect, RuntimeError)

# So many messages a phone hasn't taken yet (five seconds of his voice): its
# connection is dead, or too slow for a conversation.
_TOO_MANY = 50

# A phone that hears nothing takes its connection for dead, so while GPT-Live
# has nothing to say (it hardly ever does), the line itself does.
_ALIVE_EVERY = 1.0
_ALIVE = '{"type": "call.alive"}'

# How long the last messages, and then the closing itself, may take.
_CLOSE_TIMEOUT = 2.0


class _Connection:
    def __init__(self, socket: WebSocket) -> None:
        self.socket = socket
        self.to_send: asyncio.Queue[str | None] = asyncio.Queue()
        self.dropped = asyncio.Event()


async def _nothing(away: float) -> None:
    pass


class Line:
    """`within`: how many seconds the phone has to come back; 0: it can't."""

    def __init__(self, within: float = 0.0) -> None:
        self.id = uuid4().hex  # what the phone comes back with
        self.within = within
        self.on_break: Callable[[], None] = lambda: None
        self.on_return: Callable[[float], Awaitable[None]] = _nothing
        self._now: _Connection | None = None
        self._said: asyncio.Queue[str | WebSocketDisconnect] = asyncio.Queue()
        self._waiting: asyncio.TimerHandle | None = None
        self._hung_up = False
        self._over = False

    # ---- The relay's side ---------------------------------------------------

    async def receive_text(self) -> str:
        """What the phone says next, over whichever connection. Raises once it
        has hung up, or hasn't come back in time."""
        said = await self._said.get()
        if isinstance(said, WebSocketDisconnect):
            raise said
        return said

    async def send_text(self, raw: str) -> None:
        """To the phone; lost while it is away."""
        now = self._now
        if now is None:
            return
        now.to_send.put_nowait(raw)
        if self.within and now.to_send.qsize() > _TOO_MANY:
            now.dropped.set()

    async def close(self) -> None:
        """The call is over: what was still to be sent goes out, then the
        connection is closed."""
        self._over = True
        self._stop_waiting()
        if self._now is not None:
            self._now.to_send.put_nowait(None)
            asyncio.get_running_loop().call_later(_CLOSE_TIMEOUT, self._now.dropped.set)

    # ---- The phone's side -----------------------------------------------------

    def carry(self, socket: WebSocket, away: float | None = None) -> Coroutine[Any, Any, None]:
        """`socket` is the phone's connection from now on. What this returns
        runs it, in that connection's own route, until it breaks, the next one
        takes its place, or the call is over. `away`: the phone is back, and
        how long it heard nothing."""
        mine = _Connection(socket)
        if self._now is not None:  # dead, although nobody has noticed
            self._now.dropped.set()
        self._now = mine
        self._stop_waiting()
        if self._over:  # it ended while the phone was on its way back
            mine.to_send.put_nowait(None)
        return self._run(mine, away)

    async def _run(self, mine: _Connection, away: float | None) -> None:
        if away is not None:
            try:
                await self.on_return(away)
            except Exception:
                log.exception("could not say that the phone is back")
        listening = asyncio.create_task(self._listen(mine))
        talking = asyncio.create_task(self._talk(mine))
        dropped = asyncio.create_task(mine.dropped.wait())
        tasks = (listening, talking, dropped)
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            # (Not `gather`: a cancel of ours that comes now would leave it as a
            # new one, which whoever sent it doesn't know.)
            await asyncio.wait(tasks)
            if self._now is mine:
                self._now = None
                self._broke()
            with suppress(*GONE, TimeoutError):
                async with asyncio.timeout(_CLOSE_TIMEOUT):
                    await mine.socket.close(status.WS_1000_NORMAL_CLOSURE)

    async def _listen(self, mine: _Connection) -> None:
        try:
            while True:
                raw = await mine.socket.receive_text()
                if '"session.close"' in raw:
                    self._hung_up = True
                self._said.put_nowait(raw)
        except WebSocketDisconnect as e:
            if e.code == status.WS_1012_SERVICE_RESTART:  # this server is stopping
                self._hung_up = True

    async def _talk(self, mine: _Connection) -> None:
        raw: str | None = ""
        while raw is not None:
            try:
                async with asyncio.timeout(_ALIVE_EVERY if self.within else None):
                    raw = await mine.to_send.get()
            except TimeoutError:
                raw = _ALIVE
            if raw is not None:
                await mine.socket.send_text(raw)

    def _broke(self) -> None:
        if self._over:
            return
        if self._hung_up or not self.within:
            self.hang_up()
            return
        self.on_break()
        self._waiting = asyncio.get_running_loop().call_later(self.within, self.hang_up)

    def _stop_waiting(self) -> None:
        if self._waiting is not None:
            self._waiting.cancel()
            self._waiting = None

    def hang_up(self) -> None:
        """Ends the call from the phone's side."""
        self._said.put_nowait(WebSocketDisconnect(status.WS_1000_NORMAL_CLOSURE))


class Lines:
    """The calls running in this process: one for each learner at most."""

    def __init__(self) -> None:
        self._running: dict[UUID, Line] = {}

    def began(self, learner_id: UUID, line: Line) -> None:
        """A learner who calls again has put the other phone down, or it has
        crashed: that call ends, and doesn't use up their day."""
        other = self._running.get(learner_id)
        self._running[learner_id] = line
        if other is not None:
            other.hang_up()

    def ended(self, learner_id: UUID, line: Line) -> None:
        if self._running.get(learner_id) is line:
            del self._running[learner_id]

    def hang_up(self, learner_id: UUID) -> None:
        """Ends their call, if one is running (they deleted their account)."""
        if (line := self._running.get(learner_id)) is not None:
            line.hang_up()

    def find(self, learner_id: UUID, line_id: str) -> Line | None:
        line = self._running.get(learner_id)
        return line if line is not None and line.id == line_id else None


_lines = Lines()


def get_lines() -> Lines:
    return _lines
