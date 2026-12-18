"""content/snapshot/: every piece and topic as the database holds it, as
files, so content is backed up and its changes can be read in git.

`scripts/pieces.py export` writes it from the database (all owners). The
seed compares the repo's content (content/topics/) with it to write only
what changed, and then notes what it wrote here.

    snapshot/topics/<id>.json   a topic: its fields, `row` (position, status,
                                owner …) and its pieces in order, whole
    snapshot/pieces/<group>.json   the pieces in no topic, by batch (or owner)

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


def _blank(value: Any) -> bool:
    """Nothing worth writing: unset, false, empty. (A position of 0 is
    something.)"""
    return value is None or value is False or value == "" or value == []


def piece_entry(row: Mapping[str, Any], optional: bool | None = None) -> Json:
    out: Json = {"id": row["id"], "type": row["type"], "v": row["v"]}
    if optional:
        out["optional"] = True
    out["row"] = {k: row[k] for k in PIECE_ROW if not _blank(row.get(k))}
    out["data"] = row["data"]
    return out


def topic_entry(row: Mapping[str, Any], pieces: Iterable[Json]) -> Json:
    out = {k: row[k] for k in TOPIC_FIELDS if row.get(k) is not None}
    out["row"] = {k: row[k] for k in TOPIC_ROW if not _blank(row.get(k))}
    out["pieces"] = list(pieces)
    return out


@dataclass
class Snapshot:
    topics: dict[str, Json] = field(default_factory=dict)  # id -> topic entry
    loose: dict[str, Json] = field(default_factory=dict)  # pieces in no topic, by id

    def pieces(self) -> dict[str, Json]:
        """Every piece by id."""
        out = dict(self.loose)
        for topic in self.topics.values():
            for piece in topic["pieces"]:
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
    for name in ("topics", "pieces"):
        shutil.rmtree(root / name, ignore_errors=True)
        (root / name).mkdir(parents=True, exist_ok=True)
    for topic_id, topic in sorted(snapshot.topics.items()):
        (root / "topics" / f"{topic_id}.json").write_text(_dump(topic), encoding="utf-8")
    groups: dict[str, list[Json]] = {}
    for _, piece in sorted(snapshot.loose.items()):
        groups.setdefault(group_of(piece), []).append(piece)
    for name, pieces in sorted(groups.items()):
        (root / "pieces" / f"{name}.json").write_text(_dump({"pieces": pieces}),
                                                      encoding="utf-8")
    return len(snapshot.topics) + len(groups)


def read(root: Path) -> Snapshot:
    out = Snapshot()
    if not root.is_dir():
        return out
    for path in sorted((root / "topics").glob("*.json")):
        topic = json.loads(path.read_text(encoding="utf-8"))
        out.topics[topic["id"]] = topic
    for path in sorted((root / "pieces").glob("*.json")):
        for piece in json.loads(path.read_text(encoding="utf-8"))["pieces"]:
            out.loose[piece["id"]] = piece
    return out


def of_rows(topics: Iterable[Mapping[str, Any]], composition: Iterable[Mapping[str, Any]],
            pieces: Iterable[Mapping[str, Any]]) -> Snapshot:
    """The snapshot of the database's rows: `topics` (every column),
    `composition` (topic_id, position, piece_id, optional, in order) and
    `pieces` (every column)."""
    by_id = {p["id"]: p for p in pieces}
    placed: dict[str, list[Json]] = {}
    used = set()
    for row in composition:
        placed.setdefault(row["topic_id"], []).append(
            piece_entry(by_id[row["piece_id"]], row["optional"]))
        used.add(row["piece_id"])
    out = Snapshot()
    for topic in topics:
        out.topics[topic["id"]] = topic_entry(topic, placed.get(topic["id"], []))
    out.loose = {i: piece_entry(p) for i, p in by_id.items() if i not in used}
    return out
