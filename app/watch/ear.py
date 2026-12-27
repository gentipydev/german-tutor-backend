"""What passes through the relay, as the watch's events.

It stands where the debug log does (`LiveDebugLog`, the same methods; `Ears` gives each
frame to both), so the relay itself is as it was. Words become `say`, our own events
`send`, and of the sound only what matters is kept: when each of the two is heard
(`voice`), and once a second how much came (`flow`). That a voice is heard is measured on
the sound itself: the words come earlier than his voice and later than the learner's."""

import ast
import base64
import functools
import json
import logging
import math
import re
import sys
from array import array
from collections.abc import Callable
from typing import Any

from app.watch.reports import watcher

log = logging.getLogger(__name__)

RATE = 24000
_LOUD_DB = -50.0  # a voice; both streams are digital silence in between
_EVERY = 4  # of so many samples one is enough to tell how loud it is
_SILENT_DB = -120.0

_HIS_SOUND = '"session.output_audio.delta"'
_THEIR_SOUND = '"session.input_audio.append"'

# Two of the relay's notes, which say more than a note.
_BROKE = "THE PHONE'S CONNECTION BROKE"
_BACK = re.compile(r"^THE PHONE IS BACK after ([\d.]+) s; unheard: (.*)$", re.DOTALL)

Report = Callable[..., None]
KeepSound = Callable[[str, bytes], None]


def loudness(pcm: bytes) -> float:
    """dBFS of 16-bit samples, little-endian."""
    samples = array("h")
    samples.frombytes(pcm[:len(pcm) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    some = samples[::_EVERY]
    power = math.sumprod(some, some) / len(some) if some else 0.0
    return 10 * math.log10(power / 32768**2) if power > 0 else _SILENT_DB


class Voice:
    """One side's sound: when it is heard, and how much of it came."""

    def __init__(self, who: str, report: Report, *, quiet: float, sure_after: float = 0.0,
                 recorded: bool = False) -> None:
        self.who = who
        self._report = report
        self._quiet = quiet  # so long without a sound, and they have stopped
        self._sure_after = sure_after  # a sound shorter than this is no voice
        self._recorded = recorded  # it was heard before it came here, not after
        self._from: float | None = None  # its first sound; not yet reported: not `_on`
        self._last = 0.0  # its last sound ended
        self._on = False
        self.seconds = 0.0  # of sound so far, silence included
        self._came = 0
        self._loudest = _SILENT_DB
        self._before: float | None = None
        self._gap = 0.0

    def hear(self, pcm: bytes, now: float) -> None:
        long = len(pcm) / 2 / RATE
        db = loudness(pcm)
        self.seconds += long
        self._came += 1
        self._loudest = max(self._loudest, db)
        if self._before is not None:
            self._gap = max(self._gap, now - self._before)
        self._before = now
        start = now - long if self._recorded else now
        if db > _LOUD_DB:
            if self._from is None:
                self._from = start
            self._last = start + long
            if not self._on and self._last - self._from >= self._sure_after:
                self._on = True
                self._report("voice", who=self.who, on=True, at=round(self._from, 3))
        self.look(now)

    def look(self, now: float) -> None:
        """Whether they have stopped. (Also asked when nothing comes any more.)"""
        if self._from is not None and now - self._last >= self._quiet:
            self.stop()

    def stop(self) -> None:
        """They have stopped, or the call is over."""
        if self._on:
            self._report("voice", who=self.who, on=False, at=round(self._last, 3))
        self._from, self._on = None, False

    def second(self) -> tuple[int, float, float]:
        """Since the last time: pieces, the longest wait for one, the loudest."""
        out = self._came, round(self._gap, 2), round(self._loudest, 1)
        self._came, self._gap, self._loudest = 0, 0.0, _SILENT_DB
        return out


def _safe(method):
    """A problem in here is never the call's, but it is told."""

    @functools.wraps(method)
    def call(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception as e:
            self.failures += 1
            if self.failures <= 3:
                log.warning("the watch's %s failed", method.__name__, exc_info=True)
                self._report("watch", state="missed", what=method.__name__, error=repr(e)[:200])
            return None

    return call


class Ear:
    def __init__(self, report: Report, clock: Callable[[], float],
                 keep: KeepSound | None = None) -> None:
        self._report = report
        self._clock = clock
        self._keep = keep
        self.failures = 0
        self.tutor = Voice("tutor", report, quiet=0.7)
        self.learner = Voice("learner", report, quiet=0.9, sure_after=0.15, recorded=True)
        self._dialled = 0.0

    # ---- The connection to GPT-Live ---------------------------------------------------

    @_safe
    def opened(self, endpoint: str, start: dict) -> None:
        self._dialled = self._clock()
        self._report("openai", state="calling")

    @_safe
    def connected(self, upstream: object) -> None:
        self._report("openai", state="connected", s=round(self._clock() - self._dialled, 2))

    @_safe
    def refused(self, error: BaseException) -> None:
        self._report("openai", state="failed", error=repr(error)[:400])

    @_safe
    def closed(self, upstream: Any, ended: str) -> None:
        self._report("openai", state="closed", code=getattr(upstream, "close_code", None),
                     why=getattr(upstream, "close_reason", None) or "")

    @_safe
    def note(self, text: str) -> None:
        if text.startswith(_BROKE):
            self._report("line", state="broke")
        elif back := _BACK.match(text):
            self._report("line", state="back", away=float(back[1]),
                         unheard=str(ast.literal_eval(back[2])))
        else:
            self._report("debug", text=text[:600])

    @_safe
    def finish(self) -> None:
        """The relay is through: when each of them was heard last is known now."""
        self.tutor.stop()
        self.learner.stop()

    # ---- What GPT-Live sends ------------------------------------------------------------

    @_safe
    def received(self, raw: str | bytes) -> None:
        if isinstance(raw, bytes):
            return
        event = json.loads(raw)
        kind = event.get("type")
        if kind == "session.output_audio.delta":
            self._hear(self.tutor, event.get("delta"))
        elif kind == "session.output_transcript.delta":
            self._words("tutor", event)
        elif kind == "session.input_transcript.delta":
            self._words("learner", event)
        elif kind == "session.delegation.created":
            of = event.get("delegation") or {}
            self._report("ask", id=of.get("id"), target=of.get("target", "client"))
        elif kind == "session.usage.updated":
            usage = event.get("usage") or {}
            window = event.get("context_window") or usage.get("context_window") or {}
            self._report("usage", seconds=usage.get("seconds"), ratio=window.get("usage_ratio"))
        elif kind == "session.started":
            self._report("openai", state="started")
        elif kind == "session.closed":
            self._report("openai", state="ending", why=event.get("reason") or "")
        elif kind == "error":
            error = event.get("error") if isinstance(event.get("error"), dict) else {}
            self._report("refused", id=event.get("client_event_id") or error.get("client_event_id"),
                         error=str(error.get("message") or error.get("code") or raw)[:400])
        elif isinstance(kind, str) and kind.endswith(".appended"):
            self._report("taken", id=event.get("client_event_id"))
        else:
            self._report("openai", state="other", type=str(kind)[:80], text=raw[:600])

    def _words(self, who: str, event: dict) -> None:
        if isinstance(d := event.get("delta"), str) and d:
            self._report("say", who=who, d=d)

    def _hear(self, voice: Voice, encoded: object) -> None:
        if not isinstance(encoded, str):
            return
        pcm = base64.b64decode(encoded)
        voice.hear(pcm, self._clock())
        if self._keep is not None:
            self._keep(voice.who, pcm)

    # ---- What we send, and the phone ------------------------------------------------------

    @_safe
    def sent(self, raw: str) -> None:
        event = json.loads(raw)
        kind = str(event.get("type"))
        if kind == "session.start":  # (the prompt is reported by the route)
            return
        self._report("send", id=event.get("event_id"),
                     how=kind.removeprefix("session.").removesuffix(".append"),
                     text=event.get("content"), to=event.get("delegation_id"))

    @_safe
    def to_app(self, raw: str) -> None:
        self._report("out", event=json.loads(raw))

    @_safe
    def from_app(self, raw: str, *, forwarded: bool) -> None:
        if _THEIR_SOUND in raw:
            self._hear(self.learner, json.loads(raw).get("audio"))
            return
        try:
            event = json.loads(raw)
        except ValueError:
            event = {"type": "(not JSON)"}
        if not isinstance(event, dict):
            event = {"type": "(no event)"}
        if event.get("type") == "call.log":
            self._phone(event)
        else:
            self._report("in", event={k: v for k, v in event.items() if k != "audio"},
                         passed_on=forwarded)

    def _phone(self, event: dict) -> None:
        """What the app says about itself: `{"type": "call.log", "at": ms, "log": [{"at": ms,
        "k": "...", ...}]}`, by its own stopwatch. `at` is when it sent this, so each entry
        is as old as the difference; what the way here took is not known, and small."""
        now, sent = self._clock(), event.get("at")
        entries = event.get("log")
        for entry in entries[:200] if isinstance(entries, list) else ():
            if not isinstance(entry, dict) or not isinstance(entry.get("k"), str):
                continue
            at = entry.get("at")
            ago = (sent - at) / 1000 if _number(sent) and _number(at) else 0.0
            data = {k: v for k, v in entry.items() if k not in ("k", "at")}
            self._report("phone", what=entry["k"], at=round(now - min(max(ago, 0.0), 60.0), 3),
                         data=data)

    # ---- Once a second ----------------------------------------------------------------------

    @_safe
    def second(self, late: float = 0.0) -> None:
        """`late`: how long the server kept this waiting."""
        now = self._clock()
        self.tutor.look(now)
        self.learner.look(now)
        (down, gap_down, db_down), (up, gap_up, db_up) = self.tutor.second(), self.learner.second()
        self._report("flow", down=down, up=up, gap_down=gap_down, gap_up=gap_up,
                     db_down=db_down, db_up=db_up, late=round(late, 2),
                     pos_down=round(self.tutor.seconds, 2), pos_up=round(self.learner.seconds, 2))


def _number(x: object) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool)


class Ears:
    """The debug log and the watch's ear, as the one thing the relay knows."""

    def __init__(self, *ears: Any) -> None:
        self._ears = ears

    def __getattr__(self, name: str) -> Callable[..., None]:
        def each(*args: Any, **kwargs: Any) -> None:
            for ear in self._ears:
                getattr(ear, name)(*args, **kwargs)

        setattr(self, name, each)  # looked up once per name and call
        return each


def heard(debug: Any) -> Any:
    """What the relay tells about a call: to the debug log, and to the watch's ear if the call
    is watched."""
    w = watcher.get()
    return debug if w is None else Ears(debug, w.ear)
