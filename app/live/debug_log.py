"""Writes down everything that passes between us and GPT-Live, to study what
the model tells us. Off unless `LIVE_DEBUG_LOG` names a file.

Each session is appended to the file: the connection's handshake, every frame
both ways with its timing and all its fields, where his sound starts and
stops, how the connection closed, and an inventory of every field seen. Audio
is described (length, loudness), not dumped; with `LIVE_DEBUG_AUDIO` each
voice is also saved as a WAV beside the file. Everything but the audio is also
printed.

The file holds the conversation and the learner's prompt: keep it private.
Credentials are left out. A problem in here is never the session's: every
entry point swallows its own errors.
"""

import base64
import functools
import json
import logging
import math
import os
import time
import wave
from array import array
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import Settings

log = logging.getLogger(__name__)

_RATE = 24000
_BACKEND = Path(__file__).resolve().parents[2]
_SECRET_HEADERS = {"authorization", "cookie", "set-cookie", "proxy-authorization"}
_SECRET_KEYS = ("secret", "api_key", "authorization", "access_token", "password")

# As in the app: a 10 ms frame louder than this is sound, and this many quiet
# ones end it.
_SOUND_RMS = 0.003
_FRAME = _RATE // 100
_QUIET_FRAMES = 50


def _safe(method):
    @functools.wraps(method)
    def call(self, *args, **kwargs):
        if self._file is None:
            return None
        try:
            return method(self, *args, **kwargs)
        except Exception:
            log.warning("live debug log: %s failed", method.__name__, exc_info=True)
            return None

    return call


def _dbfs(x: float) -> str:
    return f"{20 * math.log10(x):.1f} dBFS" if x > 0 else "-inf dBFS"


def _rms(samples: array) -> float:
    if not samples:
        return 0.0
    return math.sqrt(math.sumprod(samples, samples) / len(samples)) / 32768


def _pcm(encoded: str) -> array:
    raw = base64.b64decode(encoded)
    samples = array("h")
    samples.frombytes(raw[: len(raw) // 2 * 2])
    return samples


def _clean(value: Any) -> Any:
    """Without credentials: a secret's value goes, its name stays."""
    if isinstance(value, dict):
        return {
            k: "<redacted>"
            if isinstance(v, str) and any(s in k.lower() for s in _SECRET_KEYS)
            else _clean(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


class _Field:
    """What one field held, over a session."""

    def __init__(self) -> None:
        self.count = 0
        self.types: dict[str, int] = {}
        self.low: float | None = None
        self.high: float | None = None
        self.examples: list[str] = []
        self.distinct: set[str] = set()

    def add(self, value: Any) -> None:
        self.count += 1
        kind = "null" if value is None else type(value).__name__
        self.types[kind] = self.types.get(kind, 0) + 1
        if isinstance(value, int | float) and not isinstance(value, bool):
            self.low = value if self.low is None else min(self.low, value)
            self.high = value if self.high is None else max(self.high, value)
        text = json.dumps(value, ensure_ascii=False)
        text = text if len(text) <= 90 else text[:87] + "..."
        if len(self.distinct) < 5000:
            self.distinct.add(text)
        if text not in self.examples and len(self.examples) < 6:
            self.examples.append(text)

    def describe(self, of: int) -> str:
        kinds = "|".join(self.types)
        seen = "always" if self.count == of else f"{self.count}x in {of} events"
        span = f", {self.low:g} to {self.high:g}" if self.low is not None else ""
        return (
            f"{kinds}, {seen}, {len(self.distinct)} distinct{span}; "
            f"e.g. {', '.join(self.examples)}"
        )


class _Kind:
    """One event type, in one direction."""

    def __init__(self) -> None:
        self.count = 0
        self.bytes = 0
        self.first = self.last = 0.0
        self.gaps: list[float] = []
        self.fields: dict[str, _Field] = {}

    def add(self, event: Any, size: int, at: float) -> float | None:
        gap = at - self.last if self.count else None
        if gap is None:
            self.first = at
        else:
            self.gaps.append(gap)
        self.count += 1
        self.bytes += size
        self.last = at
        self._walk("", event)
        return gap

    def _walk(self, path: str, value: Any) -> None:
        if isinstance(value, dict):
            if not value and path:
                self.fields.setdefault(path, _Field()).add({})
            for k, v in value.items():
                self._walk(f"{path}.{k}" if path else k, v)
        elif isinstance(value, list):
            if not value:
                self.fields.setdefault(f"{path}[]", _Field()).add([])
            for v in value:
                self._walk(f"{path}[]", v)
        else:
            self.fields.setdefault(path, _Field()).add(value)


class LiveDebugLog:
    def __init__(self, path: Path | None, *, audio: bool = False) -> None:
        self._file = None
        self._wavs: dict[str, wave.Wave_write] = {}
        self._raw: list[Any] = []
        self._t0 = time.monotonic()
        self._n = 0
        self._kinds: dict[tuple[str, str], _Kind] = {}
        self._mic = _Mic()
        self._sound = _Sound()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
            self._file = os.fdopen(fd, "a", encoding="utf-8", buffering=1)
        except OSError:
            log.warning("live debug log: cannot open %s", path, exc_info=True)
            return
        if audio:
            self._open_wavs(path)

    @_safe
    def _open_wavs(self, path: Path) -> None:
        at = datetime.now().strftime("%Y%m%d_%H%M%S")
        for way, who in (("OAI>APP", "tutor"), ("APP>OAI", "learner")):
            name = path.with_name(f"gpt_live_{at}_{who}.wav")
            fd = os.open(name, os.O_CREAT | os.O_TRUNC | os.O_RDWR, 0o600)
            raw = os.fdopen(fd, "w+b", buffering=0)
            self._raw.append(raw)
            self._wavs[way] = wave.open(raw, "wb")
            self._wavs[way].setparams((1, 2, _RATE, 0, "NONE", ""))
            self._line(f"{who} audio goes to {name.name}")

    @classmethod
    def for_session(cls, settings: Settings) -> "LiveDebugLog":
        name = settings.live_debug_log
        return cls(
            (_BACKEND / name).resolve() if name else None,
            audio=settings.live_debug_audio,
        )

    # ---- Writing ---------------------------------------------------------

    def _line(self, text: str, *, show: bool = True) -> None:
        now = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"{now} +{time.monotonic() - self._t0:08.3f} {text}"
        self._file.write(line + "\n")
        if show:
            print(f"GPT-Live {line[:400]}", flush=True)

    def _frame(self, way: str, raw: str, *, note: str = "") -> None:
        at = time.monotonic() - self._t0
        size = len(raw.encode())
        self._n += 1
        try:
            event = json.loads(raw)
        except ValueError:
            self._line(f"{way} #{self._n} NOT JSON ({size} B): {raw[:2000]!r}")
            return
        if not isinstance(event, dict):
            self._line(f"{way} #{self._n} NOT AN OBJECT ({size} B): {raw[:2000]}")
            return
        name = str(event.get("type", "<no type>"))
        event = _clean(event)
        audio = self._take_audio(way, name, event)
        kind = self._kinds.setdefault((way, name), _Kind())
        new = " [FIRST OF ITS KIND]" if kind.count == 0 else ""
        gap = kind.add(event, size, at)
        # The mic streams many frames a second, all alike: the first in full,
        # then one line a second.
        if way == "APP>OAI" and name == "session.input_audio.append" and not new:
            return
        since = f" gap={gap:.3f}s" if gap is not None else ""
        # Streamed pieces on one line; the rest spelled out.
        streamed = name.endswith(".delta") or name.endswith(".append")
        spelled_out = bool(new) or not streamed
        body = json.dumps(event, ensure_ascii=False, indent=2 if spelled_out else None)
        sep = "\n" if spelled_out else " "
        head = f"{way} #{self._n} {name} ({size} B{since}){note}{new}"
        self._line(f"{head}{sep}{body}", show=not audio)

    def _take_audio(self, way: str, name: str, event: dict) -> bool:
        """Puts a description in the place of a frame's audio."""
        found = False
        for key in ("delta", "audio"):
            data = event.get(key)
            if "audio" not in name or not isinstance(data, str):
                continue
            found = True
            try:
                samples = _pcm(data)
            except ValueError:
                event[key] = f"<not base64, {len(data)} chars>"
                continue
            if wav := self._wavs.get(way):
                wav.writeframes(samples.tobytes())
            peak = max((abs(s) for s in samples), default=0) / 32768
            ms = len(samples) * 1000 / _RATE
            event[key] = (
                f"<pcm {len(samples) * 2} B = {ms:.1f} ms, "
                f"rms {_dbfs(_rms(samples))}, peak {_dbfs(peak)}>"
            )
            if way == "APP>OAI":
                if line := self._mic.add(samples, time.monotonic() - self._t0):
                    self._line(line, show=False)
            else:
                for line in self._sound.add(samples):
                    self._line(line)
        return found

    # ---- What the relay tells it -----------------------------------------

    @_safe
    def opened(self, endpoint: str, start: dict) -> None:
        self._file.write("\n" + "=" * 100 + "\n")
        self._line(f"SESSION {datetime.now().astimezone().isoformat()} {endpoint}")

    @_safe
    def connected(self, upstream: Any) -> None:
        self._line(
            f"CONNECTED local={upstream.local_address} remote={upstream.remote_address} "
            f"subprotocol={upstream.subprotocol}"
        )
        self._headers("handshake request", upstream.request)
        response = upstream.response
        if response is not None:
            self._line(
                f"handshake response: {response.status_code} {response.reason_phrase}"
            )
        self._headers("handshake response", response)
        extensions = [repr(e) for e in getattr(upstream.protocol, "extensions", [])]
        self._line(f"websocket extensions: {extensions}")

    def _headers(self, what: str, message: Any) -> None:
        if message is None:
            return
        for name, value in message.headers.raw_items():
            shown = "<redacted>" if name.lower() in _SECRET_HEADERS else value
            self._line(f"{what} header {name}: {shown}", show=False)

    @_safe
    def received(self, raw: str | bytes) -> None:
        if isinstance(raw, bytes):
            self._n += 1
            self._line(f"OAI>APP #{self._n} BINARY {len(raw)} B, starts {raw[:64].hex()}")
            return
        self._frame("OAI>APP", raw)

    @_safe
    def from_app(self, raw: str, *, forwarded: bool) -> None:
        self._frame("APP>OAI", raw, note="" if forwarded else " [NOT FORWARDED]")

    @_safe
    def sent(self, raw: str) -> None:
        self._frame("US>OAI", raw)

    @_safe
    def to_app(self, raw: str) -> None:
        """An event the backend itself sends the app (tutor.*)."""
        self._frame("US>APP", raw)

    @_safe
    def note(self, text: str) -> None:
        self._line(text)

    @_safe
    def refused(self, error: BaseException) -> None:
        self._line(f"FAILED {type(error).__name__}: {error}")
        response = getattr(error, "response", None)
        if response is not None:
            self._line(f"refused with {response.status_code} {response.reason_phrase}")
            self._headers("refusal", response)
            body = getattr(response, "body", None)
            if body:
                self._line(f"refusal body: {bytes(body)[:4000].decode(errors='replace')}")

    @_safe
    def closed(self, upstream: Any, ended: str) -> None:
        self._line(
            f"CLOSED ended by {ended}; websocket code={upstream.close_code} "
            f"reason={upstream.close_reason!r} ping latency={upstream.latency * 1000:.1f} ms"
        )

    @_safe
    def finish(self) -> None:
        try:
            self._summary()
        finally:
            for wav in self._wavs.values():
                wav.close()
            for raw in self._raw:  # wave leaves a file it was handed open
                raw.close()
            self._file.close()
            self._file = None

    def _summary(self) -> None:
        total = time.monotonic() - self._t0
        out = ["", f"SUMMARY after {total:.1f} s, {self._n} frames"]
        out += self._sound.summary(total) + self._mic.summary()
        for (way, name), kind in sorted(self._kinds.items()):
            out += ["", f"{way} {name}: {kind.count} events, {kind.bytes} B, "
                        f"first +{kind.first:.3f} s, last +{kind.last:.3f} s"]
            if kind.gaps:
                gaps = sorted(kind.gaps)
                out.append(
                    f"    gap between two: min {gaps[0]:.3f}, "
                    f"median {gaps[len(gaps) // 2]:.3f}, max {gaps[-1]:.3f} s"
                )
            for path, field in kind.fields.items():
                out.append(f"    {path}: {field.describe(kind.count)}")
        self._file.write("\n".join(out) + "\n")
        kinds = {f"{w} {n}": k.count for (w, n), k in sorted(self._kinds.items())}
        print(f"GPT-Live session over after {total:.1f} s: {kinds}", flush=True)


class _Mic:
    """What the app sends of the learner's mic, a line a second."""

    def __init__(self) -> None:
        self.total = 0
        self.silent = 0
        self._since: float | None = None
        self._chunks = 0
        self._loud: list[float] = []

    def add(self, samples: array, at: float) -> str | None:
        self.total += len(samples)
        rms = _rms(samples)
        if rms == 0:
            self.silent += len(samples)
        if self._since is None:
            self._since = at
        self._chunks += 1
        self._loud.append(rms)
        if at - self._since < 1:
            return None
        line = (
            f"-- mic: {self._chunks} chunks in {at - self._since:.2f} s, loudest "
            f"{_dbfs(max(self._loud))}, all zero in {self._loud.count(0.0)}"
        )
        self._since, self._chunks, self._loud = at, 0, []
        return line

    def summary(self) -> list[str]:
        return [
            f"mic sent: {self.total / _RATE:.1f} s, of which all zero (muted or gated) "
            f"{self.silent / _RATE:.1f} s"
        ]


class _Sound:
    """Where his voice starts and stops in the audio OpenAI streams."""

    def __init__(self) -> None:
        self.total = 0
        self.spans: list[tuple[int, int]] = []
        self._rest = array("h")
        self._frames = 0
        self._start: int | None = None
        self._last = 0

    def add(self, samples: array) -> list[str]:
        self.total += len(samples)
        self._rest.extend(samples)
        lines = []
        while len(self._rest) >= _FRAME:
            frame, self._rest = self._rest[:_FRAME], self._rest[_FRAME:]
            here = self._frames
            self._frames += 1
            if _rms(frame) > _SOUND_RMS:
                if self._start is None:
                    self._start = here
                    lines.append(f"-- tutor sound starts at stream {here * 10} ms")
                self._last = here
            elif self._start is not None and here - self._last >= _QUIET_FRAMES:
                lines.append(self._stop())
        return lines

    def _stop(self) -> str:
        start, end = self._start * 10, (self._last + 1) * 10
        self.spans.append((start, end))
        self._start = None
        return f"-- tutor sound stopped at stream {end} ms, after {end - start} ms"

    def summary(self, seconds: float) -> list[str]:
        if self._start is not None:
            self._stop()
        spoken = sum(e - s for s, e in self.spans) / 1000
        streamed = self.total / _RATE
        return [
            f"tutor audio received: {streamed:.1f} s in {seconds:.1f} s; sound in {spoken:.1f} s "
            f"of it, {len(self.spans)} stretches: "
            + ", ".join(f"{s}-{e}" for s, e in self.spans)
        ]
