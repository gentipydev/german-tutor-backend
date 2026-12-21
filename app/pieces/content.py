"""The repo's own content: the files of content/ (one per topic, one per
grammar card), which reach the database through migrations
`scripts/pieces.py seed` writes.

Supabase is the source of truth for what is served; these files are where
the repo's part of it (owner `repo`) is authored. Content made in the
dashboard (owner `manual`) or imported is not here: `scripts/pieces.py
export` writes all of it into content/snapshot/ as a backup.

A topic's file holds its own fields (as catalog/topic/v1/schema.json reads
them) and `pieces`: each with its `id`, `type`, `v`, `data`, and `optional`
where the topic is still shown without it. What a piece's row holds beyond
that follows from its topic unless the file says otherwise: its level is the
topic's, a bound type belongs to the topic, a `grammar` names its pattern,
`words` and `article` list their lemmas.

A grammar card's file (content/grammar/<pattern key>.json) holds its
`pattern_key`, `rule_de`, `rule_en` and `pieces`: each with its `role`
(`example` or `exercise`). Its pieces are free, at the level its pattern
counts from (the brain's catalog), and practise its pattern."""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from app.pieces.catalog import Catalog, catalog
from app.pieces.live import LiveTopic, PieceRef
from app.topics.schemas import TopicContent, format_of

ROOT = Path(__file__).resolve().parents[2] / "content"
ORDER = "_order.json"
Json = dict[str, Any]


@dataclass(frozen=True)
class RepoPiece:
    id: str
    type: str
    v: int
    data: Json
    optional: bool
    topic_id: str | None  # for a bound piece: its topic
    level: str | None
    pattern_key: str | None
    lemmas: tuple[str, ...]
    tags: tuple[str, ...]
    role: str | None = None  # in a grammar card: "example" or "exercise"

    def row(self) -> Json:
        """Its columns in `pieces`, as the seed writes them."""
        return {"id": self.id, "type": self.type, "v": self.v, "data": self.data,
                "topic_id": self.topic_id, "level": self.level,
                "pattern_key": self.pattern_key, "lemmas": list(self.lemmas),
                "tags": list(self.tags)}


@dataclass(frozen=True)
class RepoTopic:
    id: str
    position: int
    fields: Json  # its own fields, as the topic's schema reads them
    pieces: tuple[RepoPiece, ...]

    def content(self) -> TopicContent:
        steps = [{**p.data, "kind": p.type} for p in self.pieces]
        return TopicContent.model_validate(
            self.fields | {"format": format_of([p.type for p in self.pieces]), "steps": steps})

    def live(self, rev: int = 1) -> LiveTopic:
        return LiveTopic(self.content(), rev, tuple(
            PieceRef(p.id, p.type, p.v, 1, p.optional, pattern=p.pattern_key)
            for p in self.pieces))

    def composition(self) -> list[Json]:
        """Its rows in `topic_pieces`."""
        return [{"position": n, "piece_id": p.id, "optional": p.optional}
                for n, p in enumerate(self.pieces)]


def step_content(step) -> Json:
    """A step of the backend's models as a piece's `data`: without its kind
    (the piece's own column) and without what it leaves at its default (an
    unset note, a match without pictures)."""
    return step.model_dump(mode="json", exclude={"kind"}, exclude_defaults=True)


def course_content(topic: TopicContent) -> Json | None:
    """What `topics.course` holds: the unit's place and mission; None for a
    topic outside the course."""
    return topic.course.model_dump(mode="json") if topic.course is not None else None


def lemmas_of(type_: str, data: Json) -> tuple[str, ...]:
    """What a piece is found by (`pieces.lemmas`): a words piece's words, an
    article's noun."""
    if type_ == "words":
        return tuple(w["de"] for w in data.get("words", []) if isinstance(w, dict))
    if type_ == "article" and "noun" in data:
        return (data["noun"],)
    return ()


def piece_of(raw: Json, topic: Json, known: Catalog) -> RepoPiece:
    kind = known.get(raw["type"], raw.get("v", 1))
    bound = kind is not None and kind.meta.get("binding") == "bound"
    data = raw["data"]
    return RepoPiece(
        id=raw["id"], type=raw["type"], v=raw.get("v", 1), data=data,
        optional=raw.get("optional", False),
        topic_id=topic["id"] if bound else None,
        level=raw.get("level", topic.get("level")),
        pattern_key=raw.get("pattern_key",
                            data.get("pattern") if raw["type"] == "grammar" else None),
        lemmas=tuple(raw.get("lemmas", lemmas_of(raw["type"], data))),
        tags=tuple(raw.get("tags", ())))


def topic_of(raw: Json, position: int, known: Catalog) -> RepoTopic:
    fields = {k: v for k, v in raw.items() if k != "pieces"}
    return RepoTopic(raw["id"], position, fields,
                     tuple(piece_of(p, fields, known) for p in raw["pieces"]))


def load(root: Path = ROOT, known: Catalog | None = None) -> tuple[RepoTopic, ...]:
    """Every topic of content/topics/, in the order of _order.json."""
    known = known or catalog()
    folder = root / "topics"
    order = json.loads((folder / ORDER).read_text(encoding="utf-8"))
    files = {p.stem for p in folder.glob("*.json") if p.name != ORDER}
    if set(order) != files or len(set(order)) != len(order):
        raise ValueError(f"{ORDER} lists every topic file once: "
                         f"{sorted(set(order) ^ files) or 'one is there twice'}")
    out = []
    for position, topic_id in enumerate(order):
        raw = json.loads((folder / f"{topic_id}.json").read_text(encoding="utf-8"))
        if raw.get("id") != topic_id:
            raise ValueError(f"{topic_id}.json holds the topic {raw.get('id')!r}")
        out.append(topic_of(raw, position, known))
    ids = [p.id for t in out for p in t.pieces]
    if len(set(ids)) != len(ids):
        raise ValueError("piece ids are unique across the repo's content")
    return tuple(out)


@dataclass(frozen=True)
class RepoCard:
    pattern_key: str
    position: int
    fields: Json  # pattern_key, rule_de, rule_en
    pieces: tuple[RepoPiece, ...]

    def composition(self) -> list[Json]:
        """Its rows in `grammar_card_pieces`."""
        return [{"position": n, "piece_id": p.id, "role": p.role}
                for n, p in enumerate(self.pieces)]


def card_of(raw: Json, position: int) -> RepoCard:
    from app.brain.catalog import CATALOG, DRAFTS

    key = raw["pattern_key"]
    pattern = CATALOG.get(key) or DRAFTS.get(key)
    level = pattern.min_level.value if pattern is not None and pattern.min_level else None
    pieces = tuple(RepoPiece(
        id=p["id"], type=p["type"], v=p.get("v", 1), data=p["data"], optional=False,
        topic_id=None, level=p.get("level", level), pattern_key=p.get("pattern_key", key),
        lemmas=tuple(p.get("lemmas", lemmas_of(p["type"], p["data"]))),
        tags=tuple(p.get("tags", ())), role=p["role"]) for p in raw["pieces"])
    return RepoCard(key, position, {k: v for k, v in raw.items() if k != "pieces"}, pieces)


def load_cards(root: Path = ROOT) -> tuple[RepoCard, ...]:
    """Every grammar card of content/grammar/, in the order of _order.json."""
    folder = root / "grammar"
    if not folder.is_dir():
        return ()
    order = json.loads((folder / ORDER).read_text(encoding="utf-8"))
    files = {p.name.removesuffix(".json") for p in folder.glob("*.json") if p.name != ORDER}
    if set(order) != files or len(set(order)) != len(order):
        raise ValueError(f"grammar/{ORDER} lists every card file once: "
                         f"{sorted(set(order) ^ files) or 'one is there twice'}")
    out = []
    for position, key in enumerate(order):
        raw = json.loads((folder / f"{key}.json").read_text(encoding="utf-8"))
        if raw.get("pattern_key") != key:
            raise ValueError(f"grammar/{key}.json holds the card {raw.get('pattern_key')!r}")
        out.append(card_of(raw, position))
    return tuple(out)


@cache
def repo_cards() -> tuple[RepoCard, ...]:
    """The repo's grammar cards, read once per process."""
    return load_cards()


@cache
def repo_topics() -> tuple[RepoTopic, ...]:
    """The repo's topics, read once per process."""
    return load()
