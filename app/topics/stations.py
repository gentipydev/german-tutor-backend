"""A topic's stations (the course, 2026-12-17): what a learner has done of
it, apart from their score. Pure: no I/O.

A training (A0–A2, and B1's units), as a unit, has: `words`, `listen` (Hören), `dialogue`,
`exercises` (the classic ones and the listening ones), `grammar` (where a
card fits), then `probe` (the dialogue spoken with the tutor's recordings)
and `sprechzeit` (the live call). A preparation (B1–C2) has `reading`,
`expressions`, `exercises`, `argue`.

A station is done once all its steps were done in one go; the app says so
(POST /v1/topics/{id}/stations), station by station. `sprechzeit` is the
server's own to mark (it knows how the call went).

**What a learner did before the course stays done:** a training with a
result counts its words, dialogue and exercises as done (`carried`); the
preparations' results from before were written into the stations by the
migration."""

from collections.abc import Mapping
from datetime import datetime
from typing import Literal, get_args

from app.topics.schemas import Progress, TopicContent

Station = Literal["words", "listen", "dialogue", "exercises", "grammar", "probe",
                  "sprechzeit", "reading", "expressions", "argue"]
STATIONS: tuple[str, ...] = get_args(Station)

# The station each step kind belongs to.
STATION_OF: dict[str, str] = {
    "words": "words", "listen": "listen", "dialogue": "dialogue",
    "gap": "exercises", "build": "exercises", "article": "exercises",
    "match": "exercises", "choice": "exercises", "hear_pick": "exercises",
    "hear_build": "exercises", "hear_word": "exercises",
    "grammar": "grammar", "reading": "reading", "expressions": "expressions",
    "argue": "argue",
}

# After a unit's steps: spoken with the recordings, then live.
SPEAKING: tuple[str, ...] = ("probe", "sprechzeit")

# What the app may not report: the server marks it itself.
SERVER_MARKED = frozenset({"sprechzeit"})

# What a training's result from before the course stands for.
CARRIED = ("words", "dialogue", "exercises")


def stations_of(topic: TopicContent) -> list[str]:
    """The topic's stations in order: its steps', then for a unit of the
    course the two speaking ones."""
    out = list(dict.fromkeys(STATION_OF[s.kind] for s in topic.steps))
    if topic.course is not None:
        out += SPEAKING
    return out


def reportable(topic: TopicContent, station: str) -> bool:
    """Whether the app may say `station` of `topic` is done."""
    return station in stations_of(topic) and station not in SERVER_MARKED


def carried(topic: TopicContent, progress: Progress | None) -> dict[str, datetime]:
    """The stations a result stands for by itself: a training's words,
    dialogue and exercises, done when it was first finished."""
    if progress is None or topic.format != "training":
        return {}
    return dict.fromkeys(CARRIED, progress.first_done_at)


def done(topic: TopicContent, progress: Progress | None,
         stored: Mapping[str, datetime]) -> dict[str, datetime]:
    """Every station of `topic` the learner has done, with when (the last
    time): what was stored, and what their result carries."""
    mine = stations_of(topic)
    out = {s: at for s, at in carried(topic, progress).items() if s in mine}
    out.update({s: at for s, at in stored.items() if s in mine})
    return {s: out[s] for s in mine if s in out}
