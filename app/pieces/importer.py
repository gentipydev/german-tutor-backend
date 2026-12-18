"""The door for content from outside (the content pipeline): a file of
pieces, one JSON object per line, read, checked and compared for duplicates.
Pure: lines and what the database already holds in, drafts and a report
out. `scripts/pieces.py import` does the reading and the writing.

The format is catalog/IMPORT.md. Nothing imported is ever published by the
import: drafts only (owner `import`)."""

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from app.pieces.catalog import Catalog
from app.pieces.checks import Context
from app.pieces.content import lemmas_of

Json = dict[str, Any]
FIELDS = {"type", "v", "data", "level", "tags", "lemmas", "external_id", "pattern_key",
          "origin", "licence", "attribution", "source", "notes"}
LEVELS = ("A0", "A1", "A2", "B1", "B2", "C1", "C2")
BEGINNERS = ("A0", "A1", "A2")
_SPACE = re.compile(r"\s+")


def normalised(value: Any) -> Any:
    """A piece's data with what doesn't matter evened out: Unicode's one
    spelling of each letter, single spaces, none at the ends."""
    if isinstance(value, str):
        return _SPACE.sub(" ", unicodedata.normalize("NFC", value)).strip()
    if isinstance(value, list):
        return [normalised(v) for v in value]
    if isinstance(value, dict):
        return {k: normalised(v) for k, v in value.items()}
    return value


def fingerprint(type_: str, data: Any) -> str:
    """What two pieces with the same content share."""
    canonical = json.dumps([type_, normalised(data)], sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:20]


@dataclass
class Line:
    number: int
    row: Json | None = None  # the draft to insert
    errors: list[str] = field(default_factory=list)  # why it isn't taken
    warnings: list[str] = field(default_factory=list)
    duplicate_of: str | None = None

    @property
    def taken(self) -> bool:
        return self.row is not None and not self.errors and self.duplicate_of is None


@dataclass
class Imported:
    batch: str
    lines: list[Line]

    @property
    def rows(self) -> list[Json]:
        return [line.row for line in self.lines if line.taken]

    def report(self) -> str:
        taken = len(self.rows)
        dupes = [line for line in self.lines if line.duplicate_of]
        bad = [line for line in self.lines if line.errors]
        warned = [line for line in self.lines if line.taken and line.warnings]
        out = [f"batch {self.batch}: {len(self.lines)} lines: {taken} taken as drafts, "
               f"{len(dupes)} duplicates, {len(bad)} refused, {len(warned)} with warnings"]
        by_type: dict[str, int] = {}
        for row in self.rows:
            by_type[row["type"]] = by_type.get(row["type"], 0) + 1
        if by_type:
            out.append("  taken: " + ", ".join(f"{n} {t}" for t, n in sorted(by_type.items())))
        for line in bad:
            out.append(f"  line {line.number}: refused: " + "; ".join(line.errors))
        for line in dupes:
            out.append(f"  line {line.number}: a duplicate of {line.duplicate_of}")
        for line in warned:
            out.append(f"  line {line.number}: " + "; ".join(line.warnings))
        return "\n".join(out)


def _sources(raw: Any) -> list[Json]:
    if raw is None:
        return []
    return [raw] if isinstance(raw, dict) else list(raw)


def read_line(number: int, text: str, batch: str, catalog: Catalog,
              ctx: Context = Context()) -> Line:
    line = Line(number)
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as e:
        line.errors.append(f"not JSON ({e.msg})")
        return line
    if not isinstance(raw, dict):
        line.errors.append("a line is one JSON object")
        return line
    if unknown := sorted(set(raw) - FIELDS):
        line.errors.append(f"unknown fields: {', '.join(unknown)}")
    type_, v, data = raw.get("type"), raw.get("v", 1), raw.get("data")
    if not isinstance(type_, str) or not isinstance(data, dict) or not isinstance(v, int):
        line.errors.append("`type` (text), `v` (a number) and `data` (an object) are needed")
        return line
    level = raw.get("level")
    if level is not None and level not in LEVELS:
        line.errors.append(f"level {level!r} isn't one of {', '.join(LEVELS)}")
        level = None
    sources = _sources(raw.get("source"))
    if any(not isinstance(s, dict) for s in sources):
        line.errors.append("`source` is an object or a list of objects")
        sources = []
    origin = raw.get("origin") or ("scraped" if sources else "generated")
    if origin not in ("scraped", "generated", "authored", "manual"):
        line.errors.append(f"origin {origin!r}")
    licence = raw.get("licence")
    if licence is None and len({s.get("licence") for s in sources}) == 1:
        licence = sources[0].get("licence")
    attribution = raw.get("attribution") or "; ".join(dict.fromkeys(
        s["attribution"] for s in sources if s.get("attribution"))) or None
    found = catalog.check_piece(type_, v, data, Context(
        level=level, patterns=ctx.patterns, cards=ctx.cards, lexicon=ctx.lexicon,
        spelling=ctx.spelling))
    found += catalog.check_source(origin, licence, attribution)
    line.errors += [f"{i.path or type_}: {i.message}" for i in found.errors]
    line.warnings += [f"{i.path or type_}: {i.message}" for i in found.warnings]
    if level is not None and level not in BEGINNERS:
        line.warnings.append(f"level {level}: the catalog's depth is A0 to A2")
    kind = catalog.get(type_, v)
    if kind is not None and kind.meta.get("binding") == "bound":
        line.warnings.append(f"a {type_} belongs to one topic: set topic_id before publishing")
    line.row = {
        "type": type_, "v": v, "data": data, "level": level,
        "tags": list(raw.get("tags") or []),
        "lemmas": list(raw.get("lemmas") or lemmas_of(type_, data)),
        "pattern_key": raw.get("pattern_key"), "external_id": raw.get("external_id"),
        "origin": origin, "licence": licence, "attribution": attribution,
        "source_url": sources[0].get("url") if sources else None,
        "source_title": sources[0].get("title") if sources else None,
        "sources": sources or None, "notes": raw.get("notes"),
        "batch": batch, "owner": "import", "status": "draft",
    }
    return line


def read(lines: Iterable[str], batch: str, catalog: Catalog,
         existing: Iterable[Mapping[str, Any]] = (), ctx: Context = Context()) -> Imported:
    """Every line checked, and held against what is there already
    (`existing`: id, type, data, external_id of the pieces in the database)
    and against the lines before it: the same `external_id`, or the same
    normalised data, is a duplicate and isn't taken."""
    by_external: dict[str, str] = {}
    by_content: dict[str, str] = {}
    for row in existing:
        if row.get("external_id"):
            by_external[row["external_id"]] = row["id"]
        by_content[fingerprint(row["type"], row["data"])] = row["id"]
    out = []
    for number, text in enumerate(lines, 1):
        if not text.strip():
            continue
        line = read_line(number, text, batch, catalog, ctx)
        if line.row is not None:
            mark = fingerprint(line.row["type"], line.row["data"])
            external = line.row["external_id"]
            line.duplicate_of = (by_external.get(external) if external else None) or (
                by_content.get(mark))
            if line.duplicate_of is None and not line.errors:
                here = f"line {number}"
                by_content[mark] = here
                if external:
                    by_external[external] = here
        out.append(line)
    return Imported(batch, out)
