"""A watched call on disk, written by a thread of its own: a slow disk holds up no call,
and what was written is still there if the server stops in the middle of a sentence.

    <WATCH_DIR>/2026-12-25_135805_emma_3f1c/
        events.jsonl               everything, one event a line, as it happened
        tutor.pcm, learner.pcm     both voices, with WATCH_AUDIO (16 bit, 24 kHz, mono)
        call.json                  its line in the list of calls
        prompt.txt                 what the tutor was told at the start
        summary.txt                what was right and what wasn't, to read

It holds a private conversation: only the owner of the computer can read it."""

import json
import logging
import os
import queue
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

log = logging.getLogger(__name__)

CALL_ID = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}_[a-z]{1,20}_[0-9a-f]{4}$")
_EVENTS, _CARD = "events.jsonl", "call.json"


class Disk:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.error: str | None = None  # why nothing is kept any more
        self._todo: queue.SimpleQueue[tuple[str, bytes, bool] | None] = queue.SimpleQueue()
        self._files: dict[str, BinaryIO] = {}
        self._thread = threading.Thread(target=self._run, name="watch-disk", daemon=True)
        self._thread.start()

    # ---- From the call: never waits ---------------------------------------------------

    def line(self, event: str) -> None:
        """One event, as JSON."""
        self._add(_EVENTS, event.encode() + b"\n")

    def sound(self, who: str, pcm: bytes) -> None:
        self._add(f"{who}.pcm", pcm)

    def text(self, name: str, text: str) -> None:
        """A whole file, in place of what it held."""
        if self.error is None:
            self._todo.put((name, text.encode(), True))

    def card(self, card: dict) -> None:
        self.text(_CARD, json.dumps(card, ensure_ascii=False))

    def close(self) -> None:
        self._todo.put(None)

    def wait(self, seconds: float = 5.0) -> None:
        """Until all is written (tests, and a server that stops)."""
        self._thread.join(seconds)

    def _add(self, name: str, data: bytes) -> None:
        if self.error is None:
            self._todo.put((name, data, False))

    # ---- The thread ---------------------------------------------------------------------

    def _run(self) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            while (job := self._todo.get()) is not None:
                name, data, whole = job
                if whole:
                    self._replace(name, data)
                else:
                    self._file(name).write(data)
                if self._todo.empty():
                    for f in self._files.values():
                        f.flush()
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            log.warning("a watched call is no longer kept on disk", exc_info=True)
        finally:
            for f in self._files.values():
                try:
                    f.close()
                except OSError:
                    pass

    def _file(self, name: str) -> BinaryIO:
        if name not in self._files:
            self._files[name] = self._open(name, os.O_APPEND)
        return self._files[name]

    def _replace(self, name: str, data: bytes) -> None:
        new = f"{name}.new"
        with self._open(new, os.O_TRUNC) as f:
            f.write(data)
        os.replace(self.folder / new, self.folder / name)

    def _open(self, name: str, how: int) -> BinaryIO:
        return os.fdopen(os.open(self.folder / name, os.O_WRONLY | os.O_CREAT | how, 0o600), "ab")


# ---- Calls that are over ------------------------------------------------------------------

def events_of(folder: Path) -> Iterator[dict]:
    """A saved call's events. A last line that was cut off is left out."""
    with open(folder / _EVENTS, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and "k" in event and "t" in event:
                yield event


def saved(folder: Path, most: int = 60) -> list[dict]:
    """The lines for the list of calls, the latest first."""
    try:
        names = sorted((p.name for p in folder.iterdir() if CALL_ID.match(p.name)), reverse=True)
    except OSError:
        return []
    out = []
    for name in names[:most]:
        try:
            card = json.loads((folder / name / _CARD).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            card = {}
        out.append({**card, "call": name})
    return out
