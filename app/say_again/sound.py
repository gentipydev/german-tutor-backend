"""A sentence's sound: cut out of what GPT-Live sent, and packed small enough
for a table column.

IMA ADPCM (4 bits a sample) and not AAC: a few lines here and in the app
(lib/course/say_again.dart) pack and unpack it, with no encoder to install,
and the app gets the plain samples its tutor's mouth follows."""

import io
import wave
from array import array

RATE = 24000
LOUD = 300  # a sample louder than this is speech (scripts/record_greetings.py)

_BEFORE, _AFTER = RATE * 80 // 1000, RATE * 160 // 1000  # kept around the speech
_FADE = RATE // 100

_STEPS = [
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60,
    66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371,
    408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707,
    1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132,
    7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623,
    27086, 29794, 32767,
]
_MOVES = (-1, -1, -1, -1, 2, 4, 6, 8)


def is_loud(pcm: bytes) -> bool:
    return max(map(abs, array("h", pcm)), default=0) > LOUD


def trimmed(pcm: bytes) -> bytes:
    """The speech in it with a little air around, faded at both ends; empty
    if there is none."""
    s = array("h", pcm)
    loud = [i for i, v in enumerate(s) if abs(v) > LOUD]
    if not loud:
        return b""
    s = s[max(0, loud[0] - _BEFORE):loud[-1] + 1 + _AFTER]
    n = min(_FADE, len(s) // 2)
    for i in range(n):
        s[i] = s[i] * i // n
        s[-1 - i] = s[-1 - i] * i // n
    return s.tobytes()


def _step(code: int, value: int, index: int) -> tuple[int, int]:
    """The sample a code stands for after `value`, and the next step's index."""
    step = _STEPS[index]
    move = step >> 3
    if code & 4:
        move += step
    if code & 2:
        move += step >> 1
    if code & 1:
        move += step >> 2
    value = max(-32768, min(32767, value - move if code & 8 else value + move))
    return value, max(0, min(88, index + _MOVES[code & 7]))


def pack(pcm: bytes) -> bytes:
    """Mono PCM16 as IMA ADPCM without a header: both ends start from 0, and
    the first of two samples is in a byte's low half."""
    out, value, index = bytearray(), 0, 0
    for i, sample in enumerate(array("h", pcm)):
        step, off = _STEPS[index], sample - value
        code = 8 if off < 0 else 0
        off = abs(off)
        for bit in (4, 2, 1):
            if off >= step:
                code |= bit
                off -= step
            step >>= 1
        value, index = _step(code, value, index)
        if i % 2:
            out[-1] |= code << 4
        else:
            out.append(code)
    return bytes(out)


def unpack(packed: bytes, samples: int) -> bytes:
    out, value, index = array("h"), 0, 0
    for i in range(samples):
        code = packed[i // 2] >> 4 if i % 2 else packed[i // 2] & 15
        value, index = _step(code, value, index)
        out.append(value)
    return out.tobytes()


def wav(pcm: bytes) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return file.getvalue()
