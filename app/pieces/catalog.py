"""The catalog as the backend reads it: the files of catalog/ (the one place
a piece type's format lives), loaded once per process.

This is the only module that reads those files. Checks (app/pieces/checks.py)
are pure and get a type's `schema` and `meta` from here."""

import hashlib
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from app.pieces import checks
from app.pieces.checks import Context, Piece, Report

ROOT = Path(__file__).resolve().parents[2] / "catalog"
FORMAT = 1  # the catalog's own format version (catalog.json `format`)

# Compositions: what puts pieces in order. They have a schema and a meta as
# types have, for their own fields, and live beside `types/`.
COMPOSITIONS = ("topic", "grammar_card")

Json = dict[str, Any]


def canonical(value: Any) -> str:
    """One spelling of a JSON value: keys sorted, no spaces, umlauts as they
    are. Hashes are taken over this."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def hash_of(value: Any) -> str:
    """16 hex digits of a sha256 over the canonical JSON."""
    return hashlib.sha256(canonical(value).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Example:
    name: str
    title: str
    data: Any
    level: str | None = None
    context: Json | None = None  # {"topic_id", "pieces": [{"type", "v", "data"}]}
    error: Json | None = None  # an invalid one: {"by", "rule"?, "path"?, "contains"?}
    pieces: list[Json] | None = None  # a composition's: [{"type", "v", "data", "optional"?}]


@dataclass(frozen=True)
class TypeVersion:
    type: str
    v: int
    folder: Path
    schema: Json
    meta: Json

    @property
    def key(self) -> tuple[str, int]:
        return self.type, self.v

    @property
    def name(self) -> str:
        """As `X-Pieces` and the docs write it: "gap@1"."""
        return f"{self.type}@{self.v}"

    @property
    def schema_hash(self) -> str:
        return hash_of(self.schema)

    @property
    def composition(self) -> bool:
        return self.type in COMPOSITIONS

    @property
    def template(self) -> Any:
        return json.loads((self.folder / "template.json").read_text(encoding="utf-8"))

    def examples(self, kind: str) -> list[Example]:
        """Its examples: `kind` is "valid" or "invalid"."""
        out = []
        for path in sorted((self.folder / "examples" / kind).glob("*.json")):
            raw = json.loads(path.read_text(encoding="utf-8"))
            out.append(Example(name=path.stem, title=raw.get("title", path.stem),
                               data=raw["data"], level=raw.get("level"),
                               context=raw.get("context"), error=raw.get("error"),
                               pieces=raw.get("pieces")))
        return out

    def as_def(self) -> Json:
        return {"schema": self.schema, "meta": self.meta}


@dataclass(frozen=True)
class Catalog:
    root: Path
    index: Json  # catalog.json
    common: Json  # common.json: rules for every type, licences
    versions: dict[tuple[str, int], TypeVersion]

    @property
    def hash(self) -> str:
        return self.index["hash"]

    def get(self, type_: str, v: int = 1) -> TypeVersion | None:
        return self.versions.get((type_, v))

    def types(self) -> list[TypeVersion]:
        """Every piece type version (not the compositions), in order."""
        return [t for t in self.versions.values() if not t.composition]

    def status(self, type_: str, v: int) -> str | None:
        for row in self.index["types"] + self.index.get("compositions", []):
            if (row["type"], row["v"]) == (type_, v):
                return row["status"]
        return None

    def defs(self) -> dict[tuple[str, int], Json]:
        """What checks.check_topic takes as `types`."""
        return {t.key: t.as_def() for t in self.types()}

    @property
    def common_rules(self) -> list[Json]:
        return self.common.get("rules", [])

    @property
    def licences(self) -> Json:
        return self.common["licences"]

    def check_source(self, origin: str | None, licence: str | None,
                     attribution: str | None, allowed: list[str] | None = None) -> Report:
        return checks.check_source(origin, licence, attribution, licences=self.licences,
                                   allowed=allowed,
                                   rules=self.common.get("source_rules", []))

    def nouns(self) -> dict[str, frozenset[str]]:
        """The nouns of lexicon/nouns.json, each with its article(s)."""
        raw = json.loads((self.root / "lexicon" / "nouns.json").read_text(encoding="utf-8"))
        return {noun: frozenset(articles) for noun, articles in raw["nouns"].items()}

    # ---- Checks, with the catalog's files filled in ----

    def check_piece(self, type_: str, v: int, data: Any, ctx: Context = Context()) -> Report:
        found = self.get(type_, v)
        if found is None or found.composition:
            return Report((checks.Issue("a_type_of_the_catalog", "",
                                        f"{type_}@{v} is not in the catalog"),))
        return checks.check_piece(type_, v, data, schema=found.schema, meta=found.meta,
                                  common=self.common_rules, ctx=ctx)

    def check_topic(self, fields: Json, pieces: list[Piece],
                    ctx: Context = Context()) -> Report:
        topic = self.versions["topic", 1]
        return checks.check_topic(fields, pieces, schema=topic.schema, meta=topic.meta,
                                  types=self.defs(), common=self.common_rules, ctx=ctx)


def folders(root: Path = ROOT) -> list[tuple[str, int, Path]]:
    """Every type version's folder: `types/<type>/v<n>/`, and the
    compositions' `<name>/v<n>/`."""
    out = []
    homes = [p for p in sorted((root / "types").iterdir()) if p.is_dir()] if (
        root / "types").is_dir() else []
    homes += [root / name for name in COMPOSITIONS if (root / name).is_dir()]
    for home in homes:
        for folder in sorted(home.glob("v*"), key=lambda p: int(p.name[1:])):
            out.append((home.name, int(folder.name[1:]), folder))
    return out


def files_hash(root: Path = ROOT) -> str:
    """The hash of the whole catalog: every file under types/, the
    compositions and lexicon/, and common.json, by path and content. (Not
    catalog.json, which holds it, and not the guides.)"""
    parts = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        top = rel.split("/", 1)[0]
        if path.is_file() and (top in ("types", "lexicon", *COMPOSITIONS)
                               or rel == "common.json"):
            parts.append((rel, hashlib.sha256(path.read_bytes()).hexdigest()))
    return hash_of(parts)


def load(root: Path = ROOT) -> Catalog:
    def read(path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8"))

    versions = {}
    for type_, v, folder in folders(root):
        versions[type_, v] = TypeVersion(type_, v, folder, read(folder / "schema.json"),
                                         read(folder / "meta.json"))
    return Catalog(root, read(root / "catalog.json"), read(root / "common.json"), versions)


@cache
def catalog() -> Catalog:
    """The catalog, read once per process."""
    return load()
