"""Which sentences the learner says again. The review names up to three and
writes each one out whole; what it says is checked here before it is kept."""

import re
from collections.abc import Iterable
from typing import Any, Protocol

from app.brain.base import quote
from app.brain.catalog import OTHER, worth_pointing_out
from app.brain.repository import SURE
from app.learners.schemas import CefrLevel
from app.say_again.models import Sentence

MOST = 3
MIN_WORDS, MAX_WORDS = 3, 14


class Named(Protocol):
    """What the review says: a finding's id and the whole sentence."""

    finding: int
    sentence: str


class Found(Protocol):
    id: int
    kind: str
    pattern_key: str | None
    payload: dict[str, Any]
    confidence: float | None


def words_of(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _contains(whole: list[str], part: list[str]) -> bool:
    return any(whole[i:i + len(part)] == part for i in range(len(whole) - len(part) + 1))


def _whole(text: str) -> str | None:
    """A sentence fit to be read aloud: one line without quotation marks or
    anything that reads like an instruction, of a length one can repeat."""
    line = quote(text, max_words=MAX_WORDS + 1)
    if line is None or not MIN_WORDS <= len(words_of(line)) <= MAX_WORDS \
            or len(line.split()) > MAX_WORDS:
        return None
    line = line[:1].upper() + line[1:]
    return line if line[-1] in ".!?" else f"{line}."


def pick(named: Iterable[Named], findings: Iterable[Found], rejected: Iterable[int],
         level: CefrLevel) -> list[Sentence]:
    """At most three, one for each rule, of corrections the learner sees too
    (app/notebook/rules.py `shown_mistakes`). Where the review named none that
    can be used, the corrections long enough to be said on their own."""
    gone = set(rejected)
    mine = {f.id: f for f in findings
            if f.kind == "mistake" and f.id not in gone and (f.confidence or 0) >= SURE
            and f.pattern_key and f.pattern_key != OTHER
            and worth_pointing_out(f.pattern_key, level)
            and f.payload.get("said") and f.payload.get("correct")}
    out: list[Sentence] = []

    def take(f: Found, text: str) -> None:
        line = _whole(text)
        if (line is None or len(out) == MOST or any(s.pattern_key == f.pattern_key for s in out)
                or any(words_of(s.sentence) == words_of(line) for s in out)):
            return
        out.append(Sentence(str(f.pattern_key), str(f.payload["said"]), line))

    for n in named:
        f = mine.get(n.finding)
        if f and _contains(words_of(n.sentence), words_of(str(f.payload["correct"]))):
            take(f, n.sentence)
    if not out:
        for f in mine.values():
            take(f, str(f.payload["correct"]))
    return out
