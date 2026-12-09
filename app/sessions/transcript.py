"""What gets kept from a live session's upstream events: the transcript as
turns, GPT-Live's session id and the billed seconds. Pure logic, no I/O.

GPT-Live streams each side's transcript as deltas. Consecutive deltas from
the same speaker form one turn, and a delta from the other speaker closes
it. Arrival order is kept as is, so a barge-in gives shorter turns but
loses nothing."""

import json
from dataclasses import dataclass
from typing import Literal

Speaker = Literal["tutor", "learner"]

_SPEAKERS: dict[str, Speaker] = {
    "session.output_transcript.delta": "tutor",
    "session.input_transcript.delta": "learner",
}
_STARTED = "session.started"
_USAGE = "session.usage.updated"
# Checked as substrings before parsing, so audio frames are never decoded.
_MARKERS = tuple(f'"{t}"' for t in (*_SPEAKERS, _STARTED, _USAGE))


@dataclass
class Turn:
    seq: int
    speaker: Speaker
    text: str
    start_ms: int | None = None
    end_ms: int | None = None


class TranscriptAssembler:
    def __init__(self) -> None:
        self._open: Turn | None = None
        self._done: list[Turn] = []
        self._seq = 0

    def add(
        self,
        speaker: Speaker,
        delta: str,
        start_ms: int | None = None,
        end_ms: int | None = None,
    ) -> None:
        if not delta:
            return
        turn = self._open
        if turn is not None and turn.speaker != speaker:
            self._close()
            turn = None
        if turn is None:
            self._open = Turn(-1, speaker, delta, start_ms, end_ms)
            return
        turn.text += delta
        if turn.start_ms is None:
            turn.start_ms = start_ms
        if end_ms is not None:
            turn.end_ms = end_ms

    def peek(self) -> Turn | None:
        """The turn still being spoken, as it stands, without closing it. It
        carries the seq it will get when it closes."""
        turn = self._open
        if turn is None or not turn.text.strip():
            return None
        return Turn(self._seq, turn.speaker, turn.text.strip(), turn.start_ms, turn.end_ms)

    def take_completed(self) -> list[Turn]:
        """Turns that are finished, each returned once."""
        done, self._done = self._done, []
        return done

    def take_all(self) -> list[Turn]:
        """Everything left, including the turn still being spoken."""
        self._close()
        return self.take_completed()

    def _close(self) -> None:
        turn, self._open = self._open, None
        if turn is None or not turn.text.strip():
            return
        turn.text = turn.text.strip()
        turn.seq = self._seq
        self._seq += 1
        self._done.append(turn)


class SessionLog:
    def __init__(self) -> None:
        self.transcript = TranscriptAssembler()
        self.upstream_session_id: str | None = None
        self.billed_seconds: float | None = None

    def observe(self, raw: str) -> None:
        """Feeds one upstream event, as the raw JSON text."""
        if not any(m in raw for m in _MARKERS):
            return
        try:
            event = json.loads(raw)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if speaker := _SPEAKERS.get(kind):
            delta = event.get("delta")
            if isinstance(delta, str):
                self.transcript.add(
                    speaker, delta, _int(event.get("start_ms")), _int(event.get("end_ms"))
                )
        elif kind == _STARTED:
            session = event.get("session")
            if isinstance(session, dict) and isinstance(session.get("id"), str):
                self.upstream_session_id = session["id"]
        elif kind == _USAGE:
            usage = event.get("usage")
            seconds = usage.get("seconds") if isinstance(usage, dict) else None
            if isinstance(seconds, int | float) and not isinstance(seconds, bool):
                self.billed_seconds = float(seconds)


def _int(v: object) -> int | None:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    return int(v)
