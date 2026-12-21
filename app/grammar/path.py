"""What an app needs to know of the grammar rules beyond their cards: the
content set `grammar.path` (`GET /v1/content/path`), a few kilobytes, the same
for everyone.

- `exercises`: which rule each exercise of a unit tests, by the piece's id. So
  what a learner gets right or wrong in a unit counts for the rule on their
  phone. It isn't written on the steps themselves: those are the same bytes
  for every app, and no phone fetches a topic again for it.

Only an app that says it follows the path (`grammar_path@1` in `X-Pieces`)
finds the set named in the manifest. It is made of what is kept in memory
already: no query of its own."""

import hashlib
import json
from collections.abc import Iterable

from app.pieces.live import LiveTopic

SET = "grammar.path"


def exercises_of(live: Iterable[LiveTopic]) -> dict[str, str]:
    """Each unit exercise that tests a rule, with the rule. (A unit's own
    `grammar` step names the card it shows; that is no exercise.)"""
    return {ref.id: ref.pattern for item in live for ref in item.refs
            if ref.pattern is not None and ref.type != "grammar"}


def path_of(live: Iterable[LiveTopic]) -> dict:
    """The set as it is served: `{"version", "exercises"}`."""
    body = {"exercises": exercises_of(live)}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"version": hashlib.sha256(canonical.encode()).hexdigest()[:16]} | body
