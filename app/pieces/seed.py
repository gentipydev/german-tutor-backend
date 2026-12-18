"""The repo's content on its way into the database: what changed since the
last seed, as one migration. Pure: files in, SQL text out.

`changes(wanted, snapshot)` compares the repo's topics (content/topics/)
with content/snapshot/ and keeps only what differs; `sql(changes)` writes
the upserts. Every statement is the seed's own and says so
(`app.pieces_seed`), touches only rows whose owner is `repo`, and never a
row edited by hand (`hand_edited`): those are listed as conflicts, when the
migration is written (from the snapshot) and again when it runs (a
`warning` per row it left alone)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.pieces.content import RepoTopic
from app.pieces.snapshot import TOPIC_FIELDS, Snapshot, piece_entry, topic_entry
from app.pieces.sql import jsonb, text

Json = dict[str, Any]
BEGIN = "-- seed: written by scripts/pieces.py seed from content/; edit those, not this"
END = "-- end of seed"
COMPARED = ("type", "v", "data", "topic_id", "level", "pattern_key", "lemmas", "tags")


@dataclass
class Changes:
    pieces: list[Json] = field(default_factory=list)  # rows to upsert
    retired: list[str] = field(default_factory=list)  # repo pieces no longer in content/
    topics: list[Json] = field(default_factory=list)  # {"id", "position", fields…} to upsert
    composed: list[tuple[str, list[Json]]] = field(default_factory=list)  # (topic, its rows)
    conflicts: list[str] = field(default_factory=list)  # hand-edited rows that differ

    @property
    def any(self) -> bool:
        return bool(self.pieces or self.retired or self.topics or self.composed)

    def summary(self) -> str:
        return (f"{len(self.pieces)} pieces, {len(self.topics)} topics, "
                f"{len(self.composed)} compositions, {len(self.retired)} retired")


def _array(values: Iterable[str]) -> str:
    values = list(values)
    return "array[" + ", ".join(text(v) for v in values) + "]::text[]" if values else "'{}'::text[]"


def _piece_now(entry: Json | None) -> Json | None:
    """A snapshot's piece as the columns the seed compares."""
    if entry is None:
        return None
    row = entry.get("row", {})
    return {"type": entry["type"], "v": entry["v"], "data": entry["data"],
            "topic_id": row.get("topic_id"), "level": row.get("level"),
            "pattern_key": row.get("pattern_key"), "lemmas": row.get("lemmas", []),
            "tags": row.get("tags", []), "status": row.get("status")}


def changes(wanted: Iterable[RepoTopic], snapshot: Snapshot) -> Changes:
    out = Changes()
    now = snapshot.pieces()
    mine = set()
    for topic in wanted:
        for piece in topic.pieces:
            mine.add(piece.id)
            row, old = piece.row(), now.get(piece.id)
            was = _piece_now(old)
            same = was is not None and all(was[k] == row[k] for k in COMPARED) and (
                was["status"] == "published")
            if same:
                continue
            if old is not None and old.get("row", {}).get("owner") != "repo":
                raise ValueError(f"the piece {piece.id} exists and isn't the repo's "
                                 f"(owner {old.get('row', {}).get('owner')})")
            if old is not None and old.get("row", {}).get("hand_edited"):
                out.conflicts.append(f"piece {piece.id}")
                continue
            out.pieces.append(row)
        old_topic = snapshot.topics.get(topic.id)
        old_row = (old_topic or {}).get("row", {})
        fields = {k: topic.fields.get(k) for k in TOPIC_FIELDS}
        was_fields = {k: (old_topic or {}).get(k) for k in TOPIC_FIELDS}
        composition = topic.composition()
        was_composition = [
            {"position": n, "piece_id": p["id"], "optional": p.get("optional", False)}
            for n, p in enumerate((old_topic or {}).get("pieces", []))]
        fields_same = old_topic is not None and fields == was_fields and (
            old_row.get("position") == topic.position and old_row.get("status") == "published")
        composed_same = old_topic is not None and composition == was_composition
        if fields_same and composed_same:
            continue
        if old_topic is not None and old_row.get("owner") != "repo":
            raise ValueError(f"the topic {topic.id} exists and isn't the repo's")
        if old_row.get("hand_edited"):
            out.conflicts.append(f"topic {topic.id}")
            continue
        if not fields_same:
            out.topics.append(fields | {"position": topic.position})
        if not composed_same:
            out.composed.append((topic.id, composition))
    for piece_id, entry in sorted(now.items()):
        row = entry.get("row", {})
        if row.get("owner") == "repo" and piece_id not in mine and row.get("status") != "retired":
            if row.get("hand_edited"):
                out.conflicts.append(f"piece {piece_id}")
            else:
                out.retired.append(piece_id)
    return out


def sql(found: Changes, stamp: str = "seed") -> str:
    """The migration's block. `stamp`: what the rows count as checked with
    (the checker's stamp when the seed was written), so the backend doesn't
    check them again without reason."""
    parts = [BEGIN, "select set_config('app.pieces_seed', 'on', false);",
             f"select set_config('app.pieces_catalog', {text(stamp)}, false);", ""]
    guard = "public.{t}.owner = 'repo' and not public.{t}.hand_edited"
    if found.topics:
        ids = ", ".join(text(t["id"]) for t in found.topics)
        parts += [
            "-- Out of the way first: a place is unique.",
            f"update public.topics set position = position + 10000\n"
            f"where id in ({ids}) and owner = 'repo' and not hand_edited;", ""]
        rows = ",\n".join(
            f"  ({text(t['id'])}, {t['position']}, {text(t['level'])}, {text(t['title_de'])}, "
            f"{text(t['title_en'])}, {text(t['blurb_de'])}, {text(t['blurb_en'])}, "
            f"{text(t['drawing'])}, {t['minutes']}, "
            f"{jsonb(t['course']) if t.get('course') is not None else 'null'}, "
            "'published', 'repo')" for t in found.topics)
        parts += [
            "insert into public.topics\n  (id, position, level, title_de, title_en, blurb_de, "
            "blurb_en, drawing, minutes, course, status, owner)\nvalues\n" + rows + "\n"
            "on conflict (id) do update set\n"
            "  position = excluded.position, level = excluded.level,\n"
            "  title_de = excluded.title_de, title_en = excluded.title_en,\n"
            "  blurb_de = excluded.blurb_de, blurb_en = excluded.blurb_en,\n"
            "  drawing = excluded.drawing, minutes = excluded.minutes,\n"
            "  course = excluded.course, status = excluded.status\n"
            f"where {guard.format(t='topics')};", ""]
    if found.pieces:
        rows = ",\n".join(
            f"  ({text(p['id'])}, {text(p['type'])}, {p['v']}, {jsonb(p['data'])}, "
            f"{text(p['topic_id'])}, {text(p['level'])}, {text(p['pattern_key'])}, "
            f"{_array(p['lemmas'])}, {_array(p['tags'])}, 'published', 'repo', 'authored')"
            for p in found.pieces)
        parts += [
            "insert into public.pieces\n  (id, type, v, data, topic_id, level, pattern_key, "
            "lemmas, tags, status, owner, origin)\nvalues\n" + rows + "\n"
            "on conflict (id) do update set\n"
            "  v = excluded.v, data = excluded.data, topic_id = excluded.topic_id,\n"
            "  level = excluded.level, pattern_key = excluded.pattern_key,\n"
            "  lemmas = excluded.lemmas, tags = excluded.tags, status = excluded.status\n"
            f"where {guard.format(t='pieces')};", ""]
    for topic_id, rows in found.composed:
        values = ",\n".join(
            f"    ({text(topic_id)}, {r['position']}, {text(r['piece_id'])}, "
            f"{'true' if r['optional'] else 'false'})" for r in rows)
        parts += [
            f"delete from public.topic_pieces c using public.topics t\n"
            f"where c.topic_id = t.id and t.id = {text(topic_id)} and t.owner = 'repo' "
            "and not t.hand_edited;",
            "insert into public.topic_pieces (topic_id, position, piece_id, optional)\n"
            "select v.topic_id, v.position::smallint, v.piece_id, v.optional\n"
            "from (values\n" + values + "\n  ) as v (topic_id, position, piece_id, optional)\n"
            "  join public.topics t on t.id = v.topic_id and t.owner = 'repo' "
            "and not t.hand_edited;", ""]
    if found.retired:
        parts += [
            "-- No longer in content/: retired, never deleted.",
            f"update public.pieces set status = 'retired'\nwhere id in ("
            + ", ".join(text(i) for i in found.retired)
            + ") and owner = 'repo' and not hand_edited;", ""]
    touched_pieces = [p["id"] for p in found.pieces] + found.retired
    touched_topics = sorted({t["id"] for t in found.topics} | {i for i, _ in found.composed})
    parts += [
        "-- Rows edited by hand are left as they are, and said here.",
        "do $$\ndeclare\n  r record;\nbegin\n"
        f"  for r in select id from public.pieces where id = any({_array(touched_pieces)})\n"
        "      and owner = 'repo' and hand_edited loop\n"
        "    raise warning 'seed conflict: the piece % was edited by hand; the seed left it "
        "(scripts/pieces.py conflicts)', r.id;\n  end loop;\n"
        f"  for r in select id from public.topics where id = any({_array(touched_topics)})\n"
        "      and owner = 'repo' and hand_edited loop\n"
        "    raise warning 'seed conflict: the topic % was edited by hand; the seed left it "
        "(scripts/pieces.py conflicts)', r.id;\n  end loop;\nend $$;", "",
        "select set_config('app.pieces_seed', '', false);",
        "select set_config('app.pieces_catalog', '', false);", END, ""]
    return "\n".join(parts)


def noted(snapshot: Snapshot, wanted: Iterable[RepoTopic], found: Changes) -> Snapshot:
    """The snapshot as it is once the seed ran: the repo's part of it is
    content/ again (apart from the rows left to a hand), so the next seed
    starts from there without asking the database."""
    skipped = set(found.conflicts)
    old = snapshot.pieces()
    for topic in wanted:
        if f"topic {topic.id}" in skipped:
            continue
        entries = []
        for piece in topic.pieces:
            if f"piece {piece.id}" in skipped:
                kept = {k: v for k, v in old[piece.id].items() if k != "optional"}
                entries.append(piece_entry(kept["row"] | kept, piece.optional))
            else:
                entries.append(piece_entry(piece.row() | {
                    "status": "published", "owner": "repo", "origin": "authored"},
                    piece.optional))
        snapshot.topics[topic.id] = topic_entry(
            topic.fields | {"position": topic.position, "status": "published",
                            "owner": "repo"}, entries)
    for piece_id in found.retired:
        gone = old[piece_id]
        snapshot.loose[piece_id] = piece_entry(gone["row"] | gone | {"status": "retired"})
    placed = {p["id"] for topic in snapshot.topics.values() for p in topic["pieces"]}
    snapshot.loose = {i: p for i, p in snapshot.loose.items() if i not in placed}
    return snapshot
