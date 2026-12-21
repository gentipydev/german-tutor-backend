"""Topics as they are served: built from what is live in the database
(`topics_live`, `topic_pieces`, `pieces_live`), each step knowing the piece
it came from.

The backend's models (app/topics/schemas.py) hold version 1 of every type.
A live piece of another version is converted to one the models hold
(app/pieces/convert.py); where that can't be done it is left out if it is
optional in its topic, and otherwise the topic is. A topic that doesn't
validate as a whole is left out and logged: the last line of defence, after
the checks that let it go live."""

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.pieces.convert import convert
from app.topics.schemas import COURSE_KINDS, TopicContent, format_of

log = logging.getLogger(__name__)

# The type versions the backend's models hold.
MODELLED: frozenset[int] = frozenset({1})


@dataclass(frozen=True)
class PieceRef:
    """The piece a served step came from."""

    id: str
    type: str
    v: int
    rev: int
    optional: bool = False
    # Where it came from, when its licence asks for that to be shown (CC BY,
    # CC BY-SA): {"attribution", "licence"}. The app shows it as "Quelle".
    source: tuple[tuple[str, str], ...] | None = None
    # The rule it tests (`pieces.pattern_key`). Served with the grammar path
    # alone (app/grammar/path.py), never on the step.
    pattern: str | None = None

    @property
    def name(self) -> str:
        return f"{self.type}@{self.v}"


def shown_source(licence: str | None, attribution: str | None) -> tuple | None:
    """What an app shows of a piece's source: its attribution and licence,
    when the licence's family asks for it (catalog/common.json
    `attribution_shown`)."""
    if not licence or not attribution:
        return None
    from app.pieces.catalog import catalog
    from app.pieces.checks import licence_family

    licences = catalog().licences
    family = licence_family(licence, licences["families"])
    if family not in licences["attribution_shown"]:
        return None
    return (("attribution", attribution), ("licence", licence))


@dataclass(frozen=True)
class LiveTopic:
    """A topic as served: validated, with its `rev` and, in the order of its
    steps, the piece each came from."""

    topic: TopicContent
    rev: int
    refs: tuple[PieceRef, ...]

    def __post_init__(self) -> None:
        assert len(self.refs) == len(self.topic.steps)


def plain(topic: TopicContent, rev: int = 1) -> LiveTopic:
    """A topic that didn't come from pieces (the tests' content/topics/), with
    the ids and optional marks the move gave its steps
    (20261218100300_pieces_move.sql)."""
    count: dict[str, int] = {}
    refs = []
    for step in topic.steps:
        count[step.kind] = count.get(step.kind, 0) + 1
        refs.append(PieceRef(f"{topic.id}.{step.kind}.{count[step.kind]}", step.kind, 1, 1,
                             step.kind in COURSE_KINDS))
    return LiveTopic(topic, rev, tuple(refs))


def live_of(item: "LiveTopic | TopicContent") -> LiveTopic:
    return item if isinstance(item, LiveTopic) else plain(item)


def build(fields: Mapping[str, Any], pieces: Sequence[Mapping[str, Any]]) -> LiveTopic | None:
    """A topic from its row (`topics_live`) and its live pieces in order
    (each: id, type, v, rev, data, optional). None: it can't be served."""
    steps, refs = [], []
    for piece in pieces:
        held = convert(piece["type"], piece["v"], piece["data"], MODELLED)
        if held is None:
            if piece["optional"]:
                continue
            log.error("topic %r: no model for its piece %s (%s@%s); left out", fields["id"],
                      piece["id"], piece["type"], piece["v"])
            return None
        v, data = held
        steps.append({**data, "kind": piece["type"]})
        refs.append(PieceRef(piece["id"], piece["type"], v, piece["rev"], piece["optional"],
                             shown_source(piece.get("licence"), piece.get("attribution")),
                             piece.get("pattern_key")))
    try:
        topic = TopicContent.model_validate({
            "id": fields["id"], "level": fields["level"], "title_de": fields["title_de"],
            "title_en": fields["title_en"], "blurb_de": fields["blurb_de"],
            "blurb_en": fields["blurb_en"], "drawing": fields["drawing"],
            "minutes": fields["minutes"], "course": fields["course"],
            "format": format_of([s["kind"] for s in steps]), "steps": steps,
        })
    except ValidationError:
        log.exception("topic %r doesn't validate; left out", fields["id"])
        return None
    return LiveTopic(topic, fields["rev"], tuple(refs))


def build_all(topics: Iterable[Mapping[str, Any]],
              pieces: Iterable[Mapping[str, Any]]) -> list[LiveTopic]:
    """Every live topic, in the order given; `pieces` carry their `topic_id`
    and come in order within each topic."""
    by_topic: dict[str, list[Mapping[str, Any]]] = {}
    for piece in pieces:
        by_topic.setdefault(piece["topic_id"], []).append(piece)
    return [t for row in topics
            if (t := build(row, by_topic.get(row["id"], []))) is not None]
