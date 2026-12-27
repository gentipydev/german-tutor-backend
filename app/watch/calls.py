"""The calls that this server watches: the running ones, the last few in memory, and those
on disk (WATCH_DIR).

Nobody is watched without WATCH_KEY, and then only the people in ADMIN_USER_IDS, unless
WATCH_EVERYONE says otherwise: a call is a private conversation."""

import asyncio
import logging
import secrets
import time
from collections import deque
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from app.brain.llm import TextModel, text_model_for
from app.core.config import Settings
from app.learners.schemas import Learner
from app.watch.disk import CALL_ID, Disk, events_of, saved
from app.watch.judge import Judge
from app.watch.recording import Recording
from app.watch.reports import watcher
from app.watch.story import Story

log = logging.getLogger(__name__)

_DONE = ("over", "refused")
_KEPT = 20  # calls in memory
_REPLAYED = 4  # and read from the disk


class WatchedCalls:
    def __init__(self) -> None:
        self.calls: dict[str, Recording] = {}
        self.stopping = False
        self.judging: bool | None = None  # as switched on the page; None: WATCH_JUDGE
        self.requests: deque[dict] = deque(maxlen=30)  # the app's last ones, the latest first
        self.missed: dict | None = None  # the last call that nobody was allowed to watch
        self.since = time.time()
        self._read: dict[str, tuple[list[dict], Story]] = {}

    # ---- A call begins ----------------------------------------------------------------

    def wants(self, settings: Settings, learner: Learner) -> bool:
        return settings.watch_key is not None and (
            settings.watch_everyone or learner.id in settings.admin_user_ids)

    def begin(self, settings: Settings, learner: Learner, headers: Mapping[str, str],
              model: TextModel | None = None) -> Recording | None:
        """Watches the call that this task serves, from here on; None if it isn't to be
        watched. A watch that can't begin is no reason for a call not to."""
        if not self.wants(settings, learner):
            if settings.watch_key is not None:
                self.missed = {"at": time.time(), "account": str(learner.id)}
            return None
        try:
            began = datetime.now().astimezone()
            tutor = learner.tutor
            id = f"{began:%Y-%m-%d_%H%M%S}_{tutor.id}_{secrets.token_hex(2)}"
            disk = Disk(folder_of(settings) / id) if settings.watch_dir else None
            r = Recording(id, disk=disk, keep_sound=settings.watch_audio)
            judging = self.judges(settings)
            r.report("call", tutor=tutor.name, learner=learner.display_name,
                     level=str(learner.level), began=began.isoformat(timespec="seconds"),
                     server=self.name(settings), app=headers.get("user-agent"), judge=judging)
            if judging:
                r.judge = Judge(model or text_model_for(settings), settings.brain_model, r.report)
            self._keep(r)
            watcher.set(r)
            if (task := asyncio.current_task()) is not None:
                task.add_done_callback(lambda _: r.gone())
            return r
        except Exception:
            log.warning("this call could not be watched", exc_info=True)
            return None

    def judges(self, settings: Settings) -> bool:
        return settings.watch_judge if self.judging is None else self.judging

    def judge(self, on: bool, settings: Settings, model: TextModel | None = None) -> None:
        """Switches the second opinion, for the running call as well."""
        self.judging = on
        for r in self.calls.values():
            if not r.running:
                continue
            if on and r.judge is None:
                r.judge = Judge(model or text_model_for(settings), settings.brain_model, r.report)
            elif not on and r.judge is not None:
                r.judge.stop()
                r.judge = None
            r.report("call", judge=on)

    def _keep(self, r: Recording) -> None:
        self.calls[r.id] = r
        for old in list(self.calls)[:-_KEPT]:
            if self.calls[old].closed.is_set():
                del self.calls[old]

    @staticmethod
    def name(settings: Settings) -> str:
        return settings.watch_name

    # ---- For the page -------------------------------------------------------------------

    def latest(self) -> Recording | None:
        """The running call, or the last one of this server."""
        calls = list(self.calls.values())
        return next((r for r in reversed(calls) if r.running), calls[-1] if calls else None)

    def known(self, settings: Settings) -> list[dict]:
        here = {r.id: {**r.card(), "running": r.running} for r in self.calls.values()}
        disk = {c["call"]: {**c, "state": c.get("state") if c.get("state") in _DONE else "cut"}
                for c in saved(folder_of(settings))} if settings.watch_dir else {}
        both = {**disk, **here}
        return [{"running": False, **both[id]} for id in sorted(both, reverse=True)]

    async def find(self, id: str, settings: Settings) -> tuple[list[dict], Story] | None:
        """A call's events and its story, from memory or from the disk."""
        if (r := self.calls.get(id)) is not None:
            return r.events, r.story
        if not settings.watch_dir or not CALL_ID.match(id):
            return None
        if id not in self._read:
            folder = folder_of(settings) / id
            try:
                self._read[id] = await asyncio.to_thread(replay, folder)
            except OSError:
                return None
            for old in list(self._read)[:-_REPLAYED]:
                del self._read[old]
        return self._read[id]

    # ---- The server stops ----------------------------------------------------------------

    def stop(self) -> None:
        """It was told to: the page's streams end, or they would hold it up."""
        self.stopping = True
        for r in self.calls.values():
            if r.running:
                r.report("watch", state="stopping")

    async def finish(self) -> None:
        """Writes what is still open."""
        for r in self.calls.values():
            r.finish()
        for r in self.calls.values():
            if r.disk is not None:
                await asyncio.to_thread(r.disk.wait)


def folder_of(settings: Settings) -> Path:
    return Path(settings.watch_dir or "").expanduser()


def replay(folder: Path) -> tuple[list[dict], Story]:
    story, events = Story(), []
    for event in events_of(folder):
        events.append(event)
        story.add(event)
    if story.state not in _DONE:  # the server was stopped in the middle
        story.add({"n": len(events) + 1, "t": story.t, "k": "result", "reason": "cut"})
    return events, story


# ---- The server's own log ------------------------------------------------------------------

class Troubles(logging.Handler):
    """Warnings and errors, for the call in which they were written down. One that belongs to
    none (an error in the server's own work) goes to those that are running."""

    def __init__(self, calls: WatchedCalls) -> None:
        super().__init__(logging.WARNING)
        self._calls = calls

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.name.startswith("app.watch"):
                return
            mine = watcher.get()
            to = [mine] if mine is not None else [
                r for r in self._calls.calls.values() if r.running
            ] if record.levelno >= logging.ERROR else []
            if not to:
                return
            text = record.getMessage()
            if record.exc_info and record.exc_info[1] is not None:
                text += f": {type(record.exc_info[1]).__name__}: {record.exc_info[1]}"
            for r in to:
                r.report("trouble", level=record.levelname, where=record.name, text=text[:1000])
        except Exception:
            self.handleError(record)


_calls = WatchedCalls()


def get_watched_calls() -> WatchedCalls:
    return _calls
