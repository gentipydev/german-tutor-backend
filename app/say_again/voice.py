"""The tutor's voice reads a few sentences: one short GPT-Live session, the
sentences one after another, each cut out as it ends.

GPT-Live performs more than it reads, so a clip counts only if a speech
recogniser hears exactly the sentence in it (`heard_right`)."""

import asyncio
import base64
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import suppress
from typing import Protocol

import websockets
from openai import AsyncOpenAI

from app.core.config import Settings
from app.say_again.heard import letters
from app.say_again.sound import RATE, is_loud, trimmed, wav
from app.tutor.registry import Tutor

log = logging.getLogger(__name__)

_CHUNK_SECONDS = 0.1
_SILENCE = json.dumps({
    "type": "session.input_audio.append",
    "audio": base64.b64encode(bytes(2 * int(RATE * _CHUNK_SECONDS))).decode(),
})
# So much quiet ends a sentence once all its words have come, and so much if
# they haven't (he may only be taking a breath).
_ENDS, _ENDS_ANYWAY = 0.6, 1.6
# How long he may take for one sentence (the first: with the connection's
# start), and for all of them.
_ONE, _ALL = 15.0, 45.0

_INSTRUCTIONS = """\
{opening} {persona}. You are reading single German sentences aloud for a learner \
who repeats each one after you. Say exactly the sentence you are given, word for \
word, warmly, clearly and naturally, at a calm pace, as one smooth phrase. Say \
nothing before or after it, then stay silent until you are given the next one."""


def _read(sentence: str) -> str:
    """OpenAI's own wording for text to be read word for word."""
    return ("Read the following exactly, without an introduction or explanation: "
            f"<say>{sentence}</say>")


class Voice(Protocol):
    def read(self, tutor: Tutor, voice: str,
             sentences: list[str]) -> AsyncIterator[tuple[int, bytes]]:
        """Each sentence's place in the list and its sound (PCM16, trimmed),
        as it is there; one that didn't come is left out."""

    async def heard_right(self, sentence: str, pcm: bytes) -> bool: ...


class OpenAIVoice:
    def __init__(self, settings: Settings, *, cut: Callable[[bytes], bytes] = trimmed,
                 closed: Callable[[float, float | None], None] | None = None) -> None:
        """`cut`: what is kept of a sentence's sound. `closed`: told how long each session
        lasted, and how much of it was billed (scripts/record_appointments.py)."""
        self._settings, self._cut, self._closed = settings, cut, closed

    async def read(self, tutor: Tutor, voice: str,
                   sentences: list[str]) -> AsyncIterator[tuple[int, bytes]]:
        key = self._settings.openai_api_key.get_secret_value()
        began, billed = time.monotonic(), None
        async with websockets.connect(
            self._settings.live_endpoint,
            additional_headers={"Authorization": f"Bearer {key}"}, max_size=None,
        ) as ws:
            await ws.send(json.dumps(self._start(tutor, voice, sentences[0])))
            feeding = asyncio.create_task(_feed(ws))
            try:
                for i, sentence in enumerate(sentences):
                    if i:
                        await ws.send(json.dumps({
                            "type": "session.instructions.append", "delegation_id": None,
                            "content": _read(sentence)}))
                    left = _ALL - (time.monotonic() - began)
                    sound, seconds, open_ = await _one(ws, sentence, min(_ONE, left))
                    billed = seconds or billed
                    if pcm := await asyncio.to_thread(self._cut, sound):
                        yield i, pcm
                    if not open_ or left <= _ONE / 2:
                        break
            finally:
                feeding.cancel()
                with suppress(websockets.ConnectionClosed):
                    await ws.send(json.dumps({"type": "session.close"}))
                lasted = time.monotonic() - began
                log.info("say again: %d sentences read in %.1f s, %s s billed",
                         len(sentences), lasted, billed)
                if self._closed:
                    self._closed(lasted, billed)

    def _start(self, tutor: Tutor, voice: str, first: str) -> dict:
        return {"type": "session.start", "session": {
            "model": self._settings.live_model,
            "instructions": _INSTRUCTIONS.format(opening=tutor.opening, persona=tutor.persona),
            "audio": {"format": {"type": "audio/pcm", "rate": RATE},
                      "output": {"voice": voice}},
            "input": [{"type": "message", "role": "developer",
                       "content": [{"type": "input_text", "text": _read(first)}]}],
        }}

    async def heard_right(self, sentence: str, pcm: bytes) -> bool:
        # The sentence isn't given as a hint: he would be heard to say it.
        return letters(await self.heard(pcm)) == letters(sentence)

    async def heard(self, pcm: bytes) -> str:
        key = self._settings.openai_api_key.get_secret_value()
        async with AsyncOpenAI(api_key=key, max_retries=1, timeout=10.0) as client:
            said = await client.audio.transcriptions.create(
                model=self._settings.transcribe_model, languages=["de"],
                file=("sentence.wav", await asyncio.to_thread(wav, pcm), "audio/wav"))
        return said.text


async def _feed(ws: websockets.ClientConnection) -> None:
    """A live session expects a microphone: silence."""
    with suppress(websockets.ConnectionClosed):
        while True:
            await ws.send(_SILENCE)
            await asyncio.sleep(_CHUNK_SECONDS)


async def _one(ws: websockets.ClientConnection, sentence: str,
               within: float) -> tuple[bytes, float | None, bool]:
    """One sentence as it is spoken: its sound (empty: it didn't come in
    time), the seconds GPT-Live has billed, and whether it is still there."""
    audio, said, billed = bytearray(), "", None
    quiet: float | None = None  # seconds since he last made a sound; None: not begun
    try:
        async with asyncio.timeout(max(within, 0)):
            async for raw in ws:
                event = json.loads(raw)
                kind = event.get("type", "")
                if kind == "session.output_audio.delta" and event.get("delta"):
                    chunk = base64.b64decode(event["delta"])
                    audio += chunk
                    if is_loud(chunk):
                        quiet = 0.0
                    elif quiet is not None:
                        quiet += len(chunk) / 2 / RATE
                        whole = letters(sentence) in letters(said)
                        if quiet >= (_ENDS if whole else _ENDS_ANYWAY):
                            return bytes(audio), billed, True
                elif kind == "session.output_transcript.delta":
                    said += event.get("delta") or ""
                elif kind == "session.usage.updated":
                    billed = (event.get("usage") or {}).get("seconds")
                elif kind in ("error", "session.closed"):
                    log.warning("say again: GPT-Live said %s", str(raw)[:300])
                    return b"", billed, False
    except TimeoutError:
        log.warning("say again: a sentence took too long")
        return b"", billed, True
    return b"", billed, False
