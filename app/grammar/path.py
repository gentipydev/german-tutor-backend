"""The grammar path of A0 to B1, and what else an app needs to know of the
rules beyond their cards: the content set `grammar.path`
(`GET /v1/content/path`), a few kilobytes, the same for everyone.

- `steps`: the rules in the order they are learnt (content/path.json). Each
  has its level, its place in the course, and the rules it needs first. Its
  place is either a unit whose Grammatik it is (`unit`), or a step of its own
  after a unit (`after`). `core`: nobody leaves the level without it: the
  level's check asks every one of them.
- `exercises`: which rule each exercise of a unit tests, by the piece's id. So
  what a learner gets right or wrong in a unit counts for the rule on their
  phone. It isn't written on the steps of the topics themselves: those are the
  same bytes for every app, and no phone fetches a topic again for it.

A unit's `grammar` piece names a card too: the one an app from before the path
shows. Where the two differ, the path is right: three A2 units had an A1 rule
(app/grammar/checks.py holds the path to its rules).

Only an app that says it follows the path (`grammar_path@1` in `X-Pieces`)
finds the set named in the manifest. It holds the rules that have a live card
and no others: a step whose card is still a draft is left out, and what needs
it needs what it needed. And what is learnt after A2 is only for an app that knows
that course (app/core/course.py). It is made of what is kept in memory already:
no query of its own."""

import hashlib
import json
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from app.content.topics import is_for
from app.core.course import NO_MORE, More, goes_out
from app.learners.schemas import CefrLevel
from app.pieces.live import LiveTopic

SET = "grammar.path"
FILE = Path(__file__).resolve().parents[2] / "content" / "path.json"


@dataclass(frozen=True)
class Step:
    """One rule's place on the path."""

    pattern: str  # the brain's catalog
    level: CefrLevel  # where it is learnt first
    topic: str  # the unit it goes with
    station: bool  # it is that unit's Grammatik; else a step after the unit
    needs: tuple[str, ...] = ()  # the rules before it
    core: bool = False  # the level's check asks it

    def served(self) -> dict[str, Any]:
        return {"pattern": self.pattern, "level": self.level.value,
                "unit" if self.station else "after": self.topic,
                "needs": list(self.needs)} | ({"core": True} if self.core else {})


def step_of(raw: dict[str, Any]) -> Step:
    places = {"unit", "after"} & set(raw)
    if len(places) != 1 or set(raw) - {"pattern", "level", "unit", "after", "needs", "core"}:
        raise ValueError(f"a step has a pattern, a level and one place: {raw}")
    place = places.pop()
    return Step(raw["pattern"], CefrLevel(raw["level"]), raw[place], place == "unit",
                tuple(raw.get("needs", ())), raw.get("core", False))


def load(path: Path = FILE) -> tuple[Step, ...]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return tuple(step_of(s) for s in raw["steps"])


@cache
def repo_path() -> tuple[Step, ...]:
    """content/path.json, read once per process."""
    return load()


def with_cards(steps: Sequence[Step], cards: Collection[str]) -> list[Step]:
    """The steps whose rule has a card in `cards`. What needed a rule without
    one needs what that rule needed."""
    by_pattern = {s.pattern: s for s in steps}

    def needed(step: Step) -> list[str]:
        out: list[str] = []
        for key in step.needs:
            if key in cards:
                out.append(key)
            elif key in by_pattern:
                out += needed(by_pattern[key])
        return list(dict.fromkeys(out))

    return [Step(s.pattern, s.level, s.topic, s.station, tuple(needed(s)), s.core)
            for s in steps if s.pattern in cards]


def exercises_of(live: Iterable[LiveTopic]) -> dict[str, str]:
    """Each unit exercise that tests a rule, with the rule. (A unit's own
    `grammar` step names the card it shows; that is no exercise.)"""
    return {ref.id: ref.pattern for item in live for ref in item.refs
            if ref.pattern is not None and ref.type != "grammar"}


def path_of(live: Iterable[LiveTopic], cards: Collection[str],
            steps: Sequence[Step] | None = None, more: More = NO_MORE) -> dict[str, Any]:
    """The set as it is served: `{"version", "steps", "exercises"}`. `cards`:
    the patterns that have a live card; `more`: the levels after A2 whose course the
    app gets."""
    steps = [s for s in (repo_path() if steps is None else steps) if goes_out(s.level, more)]
    body = {"steps": [s.served() for s in with_cards(steps, cards)],
            "exercises": exercises_of(t for t in live if is_for(t.topic, more))}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"version": hashlib.sha256(canonical.encode()).hexdigest()[:16]} | body
