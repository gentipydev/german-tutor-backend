"""Finding a correction's words in what the learner said (NOTEBOOK_HANDOFF.md
§2.3), so the notebook can mark them in the transcript.

A mistake's `said` went through `app.brain.base.quote()`: quotation marks
became spaces, an apostrophe inside a word became ’, and it was cut at 12
words. Its turn_seq is the exchange's first learner turn; the exchange row
lists all of them (`payload.seqs`): the analyzer read them joined across
Nico's "Mhm", so a `said` may run on from one into the next.

Matching is on words only, ignoring case, punctuation and the kind of
apostrophe; offsets are into the original text. Nothing found: None, and the
app shows the correction under the line instead of marking a wrong place."""

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Protocol

# A word: letters or digits, with apostrophes inside it ("geht's").
_WORD = re.compile(r"\w+(?:['’‘]\w+)*")
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'"})


class _Turn(Protocol):
    seq: int
    text: str


def words(text: str) -> list[tuple[str, int, int]]:
    """(normalised word, start, end) for each word of `text`. Each word is
    matched on its own folded form; its offsets stay those of the original."""
    return [(m.group().casefold().translate(_APOSTROPHES), m.start(), m.end())
            for m in _WORD.finditer(text)]


def locate(said: str, turns: Iterable[_Turn],
           taken: Mapping[int, Sequence[tuple[int, int]]] | None = None,
           ) -> tuple[int, int, int] | None:
    """(turn seq, start, end) of the first place `said` appears whole in
    `turns`, read in order as one text; a match running on into the next turn
    is marked in the turn where it starts. Places overlapping a span in
    `taken` (turn seq → spans already marked) are passed over, so the same
    words said twice get both places. Offsets are in code points."""
    wanted = [w for w, _, _ in words(said)]
    if not wanted:
        return None
    flat: list[tuple[str, int, int, int]] = []  # word, start, end, turn seq
    for turn in turns:
        flat += [(w, a, b, turn.seq) for w, a, b in words(turn.text)]
    n = len(wanted)
    for i in range(len(flat) - n + 1):
        if [w for w, _, _, _ in flat[i:i + n]] != wanted:
            continue
        seq = flat[i][3]
        start = flat[i][1]
        end = max(b for _, _, b, q in flat[i:i + n] if q == seq)
        if all(end <= x or start >= y for x, y in (taken or {}).get(seq, ())):
            return seq, start, end
    return None


def utf16(text: str, index: int) -> int:
    """A code-point offset into `text` as UTF-16 code units, as Dart counts."""
    return len(text[:index].encode("utf-16-le")) // 2
