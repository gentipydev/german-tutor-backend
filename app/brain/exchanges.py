"""Exchanges: what the learner said, between Nico's turn before it and his
reply. Pure: built from transcript turns, the same way live and in the review.

GPT-Live's transcript splits a learner's sentence when Nico says "Mhm" in the
middle of it. Those pieces are joined here, not in the transcript, so turn
numbers stay those of `session_turns`. An exchange is known by its first
learner turn (`seq`) and lists every learner turn it covers (`seqs`)."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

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
    parts: tuple[str, ...] = ()  # the learner's words, one per seq
    earlier: str = ""  # what the learner said before, already analysed: context only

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
            parts=tuple(p.text for p in parts),
        ))
        if reply is not None and not is_backchannel(reply):
            before = reply.text
        i = j + 1 if reply is not None else j
    return out


def uncovered_part(ex: Exchange, covered: Collection[int]) -> Exchange | None:
    """What of `ex` hasn't been analysed yet: all of it, none of it, or (when
    the learner went on after a long "Mhm") the turns after the analysed
    ones, with those as context. Its findings are keyed on its own first turn,
    so they never collide with the earlier ones."""
    new = [i for i, s in enumerate(ex.seqs) if s not in covered]
    if not new:
        return None
    if len(new) == len(ex.seqs):
        return ex
    texts = ex.parts or (ex.learner,) * len(ex.seqs)
    return replace(
        ex,
        seq=ex.seqs[new[0]],
        seqs=tuple(ex.seqs[i] for i in new),
        learner=" ".join(texts[i] for i in new),
        parts=tuple(texts[i] for i in new),
        earlier=" ".join(texts[i] for i in range(len(ex.seqs)) if i not in new),
    )
