"""Exchanges: what the learner said, between Nico's turn before it and his
reply. Pure: built from transcript turns, the same way live and in the review.

GPT-Live's transcript splits a learner's sentence when Nico says "Mhm" in the
middle of it. Those pieces are joined here, not in the transcript, so turn
numbers stay those of `session_turns`. An exchange is known by its first
learner turn (`seq`) and lists every learner turn it covers (`seqs`)."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.sessions.transcript import Turn

MIN_WORDS = 3  # shorter learner utterances aren't analysed
_BACKCHANNEL_WORDS = 2


@dataclass(frozen=True)
class Exchange:
    seq: int
    seqs: tuple[int, ...]
    before: str  # Nico's last real turn before it ("" at the start)
    learner: str
    reply: str  # Nico's reply so far ("" if he hasn't answered)
    learner_open: bool = False  # the learner is still speaking
    reply_closed: bool = False  # his reply is over: the learner spoke again

    @property
    def last_seq(self) -> int:
        return self.seqs[-1]

    @property
    def words(self) -> int:
        return len(self.learner.split())

    @property
    def worth_analysing(self) -> bool:
        return self.words >= MIN_WORDS


def is_backchannel(turn: Turn) -> bool:
    """A short "Mhm" or "Ja" from Nico while the learner talks."""
    return (turn.speaker == "tutor" and len(turn.text.split()) <= _BACKCHANNEL_WORDS
            and "?" not in turn.text)


def exchanges(turns: Sequence[Turn], current: Turn | None = None) -> list[Exchange]:
    """Every learner utterance in `turns` (closed, in order), plus `current`
    (the turn still being spoken, if any). A short tutor turn between two
    learner turns is a backchannel: the learner turns around it are one
    utterance."""
    items = [*turns, *([current] if current is not None else [])]
    open_seq = current.seq if current is not None else None
    out: list[Exchange] = []
    before = ""
    i = 0
    while i < len(items):
        turn = items[i]
        if turn.speaker == "tutor":
            if not is_backchannel(turn):
                before = turn.text
            i += 1
            continue
        parts = [turn]
        j = i + 1
        while (j + 1 < len(items) and is_backchannel(items[j])
               and items[j + 1].speaker == "learner"):
            parts.append(items[j + 1])
            j += 2
        reply = items[j] if j < len(items) else None
        out.append(Exchange(
            seq=parts[0].seq,
            seqs=tuple(p.seq for p in parts),
            before=before,
            learner=" ".join(p.text for p in parts),
            reply=reply.text if reply is not None else "",
            learner_open=parts[-1].seq == open_seq,
            reply_closed=reply is not None and reply.seq != open_seq,
        ))
        if reply is not None and not is_backchannel(reply):
            before = reply.text
        i = j + 1 if reply is not None else j
    return out
