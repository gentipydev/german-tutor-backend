"""One watched call, from the phone's connection to the look back afterwards.

Everything comes as `report(kind, …)`: from the ear in the relay, from the code that does
something in a call (app/watch/reports.py) and from the server's log. Each event gets a
number and a time, is kept (in memory, and on disk if there is a folder) and goes to the
story. What fails in here never reaches the call; it is written down and shown."""

import asyncio
import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from app.watch.disk import Disk
from app.watch.ear import Ear
from app.watch.judge import Judge
from app.watch.story import Story
from app.watch.summary import summary

log = logging.getLogger(__name__)

# So many events are kept: an hour's call has a third of them.
MOST = 60_000

# The call is over, but it is still looked over (app/brain/review.py): so long it waits.
REVIEW_WITHIN = 100.0

# How often a running call's line in the list is written again.
_CARD_EVERY = 10


class Recording:
    def __init__(self, id: str, *, disk: Disk | None = None, keep_sound: bool = False,
                 clock: Callable[[], float] = time.monotonic,
                 review_within: float = REVIEW_WITHIN) -> None:
        self.id = id
        self.disk = disk
        self.events: list[dict] = []
        self.story = Story()
        self.judge: Judge | None = None
        self.closed = asyncio.Event()  # nothing more will come
        self._loop = asyncio.get_running_loop()
        self._thread = threading.get_ident()
        self._clock = clock
        self._zero = clock()
        self._last = 0.0
        self._review_within = review_within
        self._reviewed = asyncio.Event()
        self._over = False
        self._disk_told = False
        self.ear = Ear(self.report, self.now, disk.sound if disk and keep_sound else None)
        self._ticking = self._loop.create_task(self._tick(), name="watch: seconds")
        self._closing: asyncio.Task | None = None
        self.report("watch", state="on", disk=disk is not None, sound=bool(disk and keep_sound))

    def now(self) -> float:
        """Seconds since it began."""
        return self._clock() - self._zero

    @property
    def running(self) -> bool:
        return not self._over

    # ---- Taking down ------------------------------------------------------------------

    def report(self, kind: str, **data: Any) -> None:
        """Never fails, from any thread."""
        if self.closed.is_set():
            return
        at = self.now()
        if threading.get_ident() == self._thread:
            self._add(at, kind, data)
            return
        try:
            self._loop.call_soon_threadsafe(self._add, at, kind, data)
        except RuntimeError:  # the server has stopped meanwhile
            pass

    def _add(self, at: float, kind: str, data: dict) -> None:
        try:
            if len(self.events) >= MOST and kind != "result":
                return
            # As it will be read from the file later: the same events, the same story.
            line = json.dumps({"n": len(self.events) + 1, "t": round(at, 3), "k": kind, **data},
                              ensure_ascii=False, default=str).encode("utf-8", "replace").decode()
            event = json.loads(line, parse_constant=lambda _: None)
            self.events.append(event)
            if self.disk is not None:
                self.disk.line(line)
            self.story.add(event)
            if self.judge is not None:
                self.judge.look(self.story)
        except Exception as e:
            log.warning("the watch could not take down %r", kind, exc_info=True)
            if kind != "watch":
                self.report("watch", state="missed", what=kind, error=repr(e)[:200])
        if kind in ("result", "refusal") and not self._over:
            self._over = True
            self._ticking.cancel()
            self._closing = self._loop.create_task(self._close(kind), name="watch: closing")
        elif kind == "review" and data.get("state") != "started":
            self._reviewed.set()

    async def _tick(self) -> None:
        due = self._loop.time() + 1
        while True:
            await asyncio.sleep(max(0.0, due - self._loop.time()))
            late = self._loop.time() - due  # the server was busy with something else
            due = max(due + 1, self._loop.time())
            self.ear.second(late)
            if self.disk is not None:
                if self.disk.error is not None and not self._disk_told:
                    self._disk_told = True
                    self.report("watch", state="disk", error=self.disk.error)
                elif len(self.events) % _CARD_EVERY == 0:
                    self.disk.card(self.card())

    # ---- The end --------------------------------------------------------------------------

    def gone(self) -> None:
        """The phone's connection has been served. If nobody said how the call ended, it
        ended with an error."""
        if not self._over:
            self.report("result", reason="error")

    async def _close(self, kind: str) -> None:
        try:
            if kind == "result":
                async with asyncio.timeout(self._review_within):
                    await self._reviewed.wait()
        except TimeoutError:
            self.report("review", state="late")
        if self.judge is not None:
            await self.judge.finish()
        self.finish()

    def finish(self) -> None:
        """Writes the last files. Also when the server stops in the middle."""
        if self.closed.is_set():
            return
        self.closed.set()
        self._over = True
        self._ticking.cancel()
        if self.judge is not None:
            self.judge.stop()
        if self.disk is not None:
            try:
                self.disk.text("prompt.txt", self.story.prompt)
                self.disk.text("summary.txt", summary(self.story))
                self.disk.card(self.card())
            except Exception:
                log.warning("the watch could not write its summary", exc_info=True)
            self.disk.close()

    def card(self) -> dict:
        return card_of(self.id, self.story)


def card_of(id: str, story: Story) -> dict:
    """Its line in the list of calls."""
    head = story.item("call") or {}
    return {"call": id, **{k: head.get(k) for k in (
        "state", "tutor", "level", "mode", "topic", "began", "long", "look", "bad", "turns",
        "usd")}}
