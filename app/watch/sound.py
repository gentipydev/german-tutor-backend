"""A piece of a watched call to listen to: the tutor on the left, the learner on the right."""

import struct
import sys
from array import array
from bisect import bisect_left
from pathlib import Path

from app.watch.ear import RATE

MOST = 60.0  # seconds at once


def clip(folder: Path, events: list[dict], start: float, end: float) -> bytes | None:
    """From `start` to `end` seconds of the call, as a WAV file; None: no sound was kept.
    Each side's sound is one long file, so where a second of the call lies in it is read
    from the `flow` events (`pos_down`, `pos_up`)."""
    start = max(0.0, start)
    end = min(max(start + 0.2, end), start + MOST)
    flow = [e for e in events if e["k"] == "flow"]
    sides = [_piece(folder / f"{who}.pcm", _at(flow, pos, start), _at(flow, pos, end))
             for who, pos in (("tutor", "pos_down"), ("learner", "pos_up"))]
    if not any(sides):
        return None
    frames = max(len(s) for s in sides)
    both = array("h", bytes(4 * frames))
    for i, side in enumerate(sides):
        side.extend([0] * (frames - len(side)))
        both[i::2] = side
    if sys.byteorder == "big":
        both.byteswap()
    data = both.tobytes()
    head = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, 2,
                       RATE, RATE * 4, 4, 16, b"data", len(data))
    return head + data


def _at(flow: list[dict], pos: str, t: float) -> float:
    """Where in the file the second `t` of the call is."""
    i = bisect_left(flow, t, key=lambda e: e["t"])
    before = flow[i - 1] if i else {"t": 0.0, pos: 0.0}
    if i == len(flow):
        return before[pos]
    after = flow[i]
    share = (t - before["t"]) / max(0.001, after["t"] - before["t"])
    return before[pos] + share * (after[pos] - before[pos])


def _piece(path: Path, start: float, end: float) -> array:
    out = array("h")
    try:
        with open(path, "rb") as f:
            f.seek(2 * int(start * RATE))
            data = f.read(2 * max(0, int((end - start) * RATE)))
    except OSError:
        return out
    out.frombytes(data[:len(data) // 2 * 2])
    if sys.byteorder == "big":
        out.byteswap()
    return out
