"""content/snapshot/: every piece and topic as the database holds it, as
files, so content is backed up and its changes can be read in git.

`scripts/pieces.py export` writes it from the database (all owners). The
seed compares the repo's content (content/topics/) with it to write only
what changed, and then notes what it wrote here.

    snapshot/topics/<id>.json   a topic: its fields, `row` (position, status,
                                owner …) and its pieces in order, whole
    snapshot/grammar/<pattern>.json   a grammar card, the same way (each of
                                its pieces with its `role`)
    snapshot/pieces/<group>.json   the pieces in no topic or card, by batch
                                (or owner)

What moves by itself is left out (rev, checksums, check columns, times), so
a file changes only when content does."""

import json
import shutil
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Json = dict[str, Any]

# A piece's columns kept in its `row` (beyond id, type, v, data), when set.
PIECE_ROW = ("status", "owner", "origin", "topic_id", "level", "pattern_key", "lemmas",
             "tags", "source_url", "source_title", "licence", "attribution", "sources",
             "external_id", "batch", "hand_edited", "notes")
TOPIC_ROW = ("position", "status", "owner", "hand_edited", "notes")
TOPIC_FIELDS = ("id", "level", "title_de", "title_en", "blurb_de", "blurb_en", "drawing",
                "minutes", "course")


def pg_order(value: Any) -> Any:
    """A JSON value with its objects' keys in the order Postgres keeps
    jsonb in (shorter keys first, then by their bytes), so a file written
    from content/ and one exported from the database are the same bytes."""
    if isinstance(value, dict):
        return {k: pg_order(value[k])
                for k in sorted(value, key=lambda k: (len(k.encode()), k.encode()))}
    if isinstance(value, list):
        return [pg_order(v) for v in value]
    return value


def _blank(value: Any) -> bool:
    """Nothing worth writing: unset, false, empty. (A position of 0 is
    something.)"""
    return value is None or value is False or value == "" or value == []


CARD_FIELDS = ("pattern_key", "rule_de", "rule_en")


def piece_entry(row: Mapping[str, Any], optional: bool | None = None,
                role: str | None = None) -> Json:
    out: Json = {"id": row["id"], "type": row["type"], "v": row["v"]}
    if optional:
        out["optional"] = True
    if role is not None:
        out["role"] = role
    out["row"] = {k: row[k] for k in PIECE_ROW if not _blank(row.get(k))}
    if "sources" in out["row"]:
        out["row"]["sources"] = pg_order(out["row"]["sources"])
    out["data"] = pg_order(row["data"])
    return out


def topic_entry(row: Mapping[str, Any], pieces: Iterable[Json]) -> Json:
    out = {k: pg_order(row[k]) for k in TOPIC_FIELDS if row.get(k) is not None}
    out["row"] = {k: row[k] for k in TOPIC_ROW if not _blank(row.get(k))}
    out["pieces"] = list(pieces)
    return out


def card_entry(row: Mapping[str, Any], pieces: Iterable[Json]) -> Json:
    out = {k: row[k] for k in CARD_FIELDS}
    out["row"] = {k: row[k] for k in TOPIC_ROW if not _blank(row.get(k))}
    out["pieces"] = list(pieces)
    return out


@dataclass
class Snapshot:
    topics: dict[str, Json] = field(default_factory=dict)  # id -> topic entry
    loose: dict[str, Json] = field(default_factory=dict)  # pieces in no topic or card
    cards: dict[str, Json] = field(default_factory=dict)  # pattern key -> card entry

    def pieces(self) -> dict[str, Json]:
        """Every piece by id."""
        out = dict(self.loose)
        for whole in (*self.topics.values(), *self.cards.values()):
            for piece in whole["pieces"]:
                out[piece["id"]] = piece
        return out


def group_of(piece: Json) -> str:
    row = piece.get("row", {})
    name = row.get("batch") or row.get("owner") or "manual"
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in name)


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def write(root: Path, snapshot: Snapshot) -> int:
    """Writes the snapshot's files, sorted, and removes those of what is
    gone. How many files it holds."""
    for name in ("topics", "grammar", "pieces"):
        shutil.rmtree(root / name, ignore_errors=True)
        (root / name).mkdir(parents=True, exist_ok=True)
    for topic_id, topic in sorted(snapshot.topics.items()):
        (root / "topics" / f"{topic_id}.json").write_text(_dump(topic), encoding="utf-8")
    for key, card in sorted(snapshot.cards.items()):
        (root / "grammar" / f"{key}.json").write_text(_dump(card), encoding="utf-8")
    groups: dict[str, list[Json]] = {}
    for _, piece in sorted(snapshot.loose.items()):
        groups.setdefault(group_of(piece), []).append(piece)
    for name, pieces in sorted(groups.items()):
        (root / "pieces" / f"{name}.json").write_text(_dump({"pieces": pieces}),
                                                      encoding="utf-8")
    return len(snapshot.topics) + len(snapshot.cards) + len(groups)


def read(root: Path) -> Snapshot:
    out = Snapshot()
    if not root.is_dir():
        return out
    for path in sorted((root / "topics").glob("*.json")):
        topic = json.loads(path.read_text(encoding="utf-8"))
        out.topics[topic["id"]] = topic
    for path in sorted((root / "grammar").glob("*.json")):
        card = json.loads(path.read_text(encoding="utf-8"))
        out.cards[card["pattern_key"]] = card
    for path in sorted((root / "pieces").glob("*.json")):
        for piece in json.loads(path.read_text(encoding="utf-8"))["pieces"]:
            out.loose[piece["id"]] = piece
    return out


def of_rows(topics: Iterable[Mapping[str, Any]], composition: Iterable[Mapping[str, Any]],
            pieces: Iterable[Mapping[str, Any]], cards: Iterable[Mapping[str, Any]] = (),
            card_composition: Iterable[Mapping[str, Any]] = ()) -> Snapshot:
    """The snapshot of the database's rows: `topics` (every column),
    `composition` (topic_id, position, piece_id, optional, in order),
    `pieces` (every column), and the same for the grammar `cards`
    (`card_composition`: pattern_key, position, piece_id, role)."""
    by_id = {p["id"]: p for p in pieces}
    placed: dict[str, list[Json]] = {}
    used = set()
    for row in composition:
        placed.setdefault(row["topic_id"], []).append(
            piece_entry(by_id[row["piece_id"]], row["optional"]))
        used.add(row["piece_id"])
    in_cards: dict[str, list[Json]] = {}
    for row in card_composition:
        in_cards.setdefault(row["pattern_key"], []).append(
            piece_entry(by_id[row["piece_id"]], role=row["role"]))
        used.add(row["piece_id"])
    out = Snapshot()
    for topic in topics:
        out.topics[topic["id"]] = topic_entry(topic, placed.get(topic["id"], []))
    for card in cards:
        out.cards[card["pattern_key"]] = card_entry(card, in_cards.get(card["pattern_key"], []))
    out.loose = {i: piece_entry(p) for i, p in by_id.items() if i not in used}
    return out
