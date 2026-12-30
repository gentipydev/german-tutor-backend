"""How loud a piece of a call's sound is, and whether somebody speaks in it. The words come
at another time than the sound: the tutor's ahead of his voice, the learner's after theirs."""

import base64
import binascii
import math
import sys
from array import array

RATE = 24000
VOICE_DB = -50.0  # his voice is louder than this; between his words it is digital silence
SILENT_DB = -120.0
_EVERY = 4  # of so many samples one is enough to tell how loud it is


def pcm_of(audio: object) -> bytes:
    """The samples in an event's base64; none if that isn't what it is."""
    try:
        return base64.b64decode(audio, validate=True) if isinstance(audio, str) else b""
    except (binascii.Error, ValueError):
        return b""


def loudness(pcm: bytes) -> float:
    """dBFS of 16-bit samples, little-endian."""
    samples = array("h")
    samples.frombytes(pcm[:len(pcm) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    some = samples[::_EVERY]
    power = math.sumprod(some, some) / len(some) if some else 0.0
    return 10 * math.log10(power / 32768**2) if power > 0 else SILENT_DB


class Microphone:
    """Whether the learner is speaking, told as the app tells it (`MicVad`,
    lib/live/live_tutor_session.dart): for a moment louder than their room is."""

    def __init__(self) -> None:
        self._floor = 0.004  # how loud the room is
        self._above = self._below = 0.0
        self.speaking = False

    def add(self, pcm: bytes) -> bool:
        seconds = len(pcm) / 2 / RATE
        level = 10 ** (loudness(pcm) / 20)
        slow = 0.3 if level < self._floor else 20.0 if self.speaking else 6.0
        self._floor += (level - self._floor) * (1 - math.exp(-seconds / slow))
        self._floor = min(max(self._floor, 0.0005), 0.05)
        if level > max(self._floor * 3.5, 0.01):
            self._above, self._below = self._above + seconds, 0.0
        else:
            self._above, self._below = 0.0, self._below + seconds
        if self._above >= 0.09:
            self.speaking = True
        elif self._below >= 0.45:
            self.speaking = False
        return self.speaking
