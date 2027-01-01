"""Whether the catalog's files hold together: `scripts/pieces_catalog.py lint`
and tests/test_pieces_catalog.py run this.

- every schema is draft-07, uses only the keywords all three validators
  read alike (catalog/README.md), is closed (`additionalProperties: false`)
  and self-contained;
- every meta has its fields, and names exactly the rules written in
  app/pieces/checks.py;
- every valid example is accepted and every invalid one refused for the
  reason it gives; templates are valid; types of full depth have their
  examples across A0 to B1;
- catalog.json lists every type version with its schema's hash, and holds
  the hash of the whole catalog."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator
from jsonschema.exceptions import SchemaError

from app.pieces import checks
from app.pieces.catalog import (
    COMPOSITIONS,
    FORMAT,
    Catalog,
    Example,
    TypeVersion,
    files_hash,
    folders,
)
from app.pieces.checks import Context, Piece, Report

Json = dict[str, Any]

# The keywords a schema may use. pg_jsonschema 0.3.3 silently ignores what
# came after draft-07 (`prefixItems`, `unevaluatedProperties`,
# `dependentRequired`), so nothing outside this list is let in.
ANNOTATIONS = {"$schema", "$id", "title", "description"}
KEYWORDS = ANNOTATIONS | {
    "type", "properties", "required", "additionalProperties", "items", "minItems",
    "maxItems", "uniqueItems", "minLength", "maxLength", "pattern", "enum", "const",
    "minimum", "maximum", "allOf", "anyOf", "oneOf", "not", "if", "then", "else",
    "definitions", "$ref",
}
TYPE_NAME = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$")
CATEGORIES = ("presentation", "exercise", "scene", "animation")
COUNTS = ("none", "one", "each_pair", "each_choice", "each_question", "five")
LEVELS = ("A0", "A1", "A2", "B1", "B2", "C1", "C2")
NEED = {"type": "string", "enum": ["no", "optional", "required"]}
RULE = {"type": "object", "additionalProperties": False,
        "required": ["name", "severity", "scope", "text"],
        "properties": {"name": {"type": "string", "pattern": "^[a-z][a-z0-9_]*$"},
                       "severity": {"enum": ["error", "warning"]},
                       "scope": {"enum": ["piece", "composition"]},
                       "text": {"type": "string", "minLength": 8}}}
META = {
    "type": "object", "additionalProperties": False,
    "required": ["type", "v", "title", "description", "category", "binding", "depth",
                 "scored", "questions", "station", "needs", "levels", "reduce_motion",
                 "screen_reader", "items", "points_at", "german", "rules"],
    "properties": {
        "type": {"type": "string"}, "v": {"type": "integer", "minimum": 1},
        "title": {"type": "string", "minLength": 1},
        "description": {"type": "string", "minLength": 20},
        "category": {"enum": list(CATEGORIES)},
        "binding": {"enum": ["free", "bound"]},
        "depth": {"enum": ["full", "carried"]},
        "scored": {"type": "boolean"},
        "questions": {"type": "object", "additionalProperties": False,
                      "required": ["count", "text"],
                      "properties": {"count": {"enum": list(COUNTS)},
                                     "text": {"type": "string", "minLength": 1}}},
        "station": {"type": "string"},
        "needs": {"type": "object", "additionalProperties": False,
                  "required": ["drawings", "audio", "network", "tutor"],
                  "properties": dict.fromkeys(["drawings", "audio", "network", "tutor"], NEED)},
        "levels": {"type": "array", "minItems": 1, "uniqueItems": True,
                   "items": {"enum": list(LEVELS)}},
        "reduce_motion": {"type": "string", "minLength": 1},
        "screen_reader": {"type": "string", "minLength": 1},
        "items": {"type": ["object", "null"]},
        "points_at": {"type": "array"},
        "german": {"type": "array", "items": {"type": "string"}},
        "rules": {"type": "array", "items": RULE},
    },
}


# ---- Schemas --------------------------------------------------------------------------

def _subschemas(node: Any, path: str = "") -> Iterator[tuple[str, Json]]:
    """Every schema inside a schema, with where it is."""
    if not isinstance(node, dict):
        return
    yield path, node
    for key in ("properties", "definitions"):
        for name, sub in node.get(key, {}).items():
            yield from _subschemas(sub, f"{path}/{key}/{name}")
    for key in ("items", "not", "if", "then", "else", "additionalProperties"):
        if isinstance(node.get(key), dict):
            yield from _subschemas(node[key], f"{path}/{key}")
    for key in ("allOf", "anyOf", "oneOf"):
        for n, sub in enumerate(node.get(key, [])):
            yield from _subschemas(sub, f"{path}/{key}/{n}")


def schema_problems(schema: Json) -> list[str]:
    out = []
    try:
        Draft7Validator.check_schema(schema)
    except SchemaError as e:
        return [f"not a draft-07 schema: {e.message}"]
    if schema.get("$schema") != "http://json-schema.org/draft-07/schema#":
        out.append("`$schema` names draft-07")
    defs = schema.get("definitions", {})
    used = set()
    for path, node in _subschemas(schema):
        where = path or "/"
        conditional = any(part in path for part in ("/if", "/then", "/else", "/not"))
        if unknown := sorted(set(node) - KEYWORDS):
            out.append(f"{where}: keywords outside the catalog's list: {', '.join(unknown)}")
        if isinstance(node.get("items"), list):
            out.append(f"{where}: `items` is one schema, not a list")
        if "$ref" in node:
            target = node["$ref"]
            if not target.startswith("#/definitions/") or target[14:] not in defs:
                out.append(f"{where}: `$ref` {target} isn't one of this schema's definitions")
            used.add(target[14:])
            if beside := sorted(set(node) - {"$ref"} - ANNOTATIONS):
                out.append(f"{where}: {', '.join(beside)} beside `$ref` (draft-07 ignores them)")
        if "properties" in node and node.get("additionalProperties") is not False \
                and not conditional:
            out.append(f"{where}: an object names its fields and takes no others "
                       "(`additionalProperties: false`)")
        if node.get("type") == "object" and "properties" not in node \
                and node.get("additionalProperties") is not False:
            out.append(f"{where}: an object without fields is closed too")
        if "pattern" in node and not (node["pattern"].startswith("^")
                                      and node["pattern"].endswith("$")):
            out.append(f"{where}: a pattern covers the whole text (^…$)")
        if (required := node.get("required")) and not conditional:
            if "properties" in node and (extra := sorted(set(required) - set(node["properties"]))):
                out.append(f"{where}: required but not a field: {', '.join(extra)}")
    if unused := sorted(set(defs) - used):
        out.append(f"definitions nobody uses: {', '.join(unused)}")
    return out


# ---- Examples -------------------------------------------------------------------------

def _pieces(raw: list[Json] | None, topic_id: str | None = None) -> list[Piece]:
    return [Piece(type=p["type"], v=p.get("v", 1), data=p["data"],
                  optional=p.get("optional", False), id=p.get("id"), role=p.get("role"))
            for p in raw or []]


def example_report(catalog: Catalog, t: TypeVersion, example: Example,
                   ctx: Context) -> Report:
    """What the checks say about an example: a composition's with its
    pieces, a piece's alone and then beside its context."""
    ctx = Context(level=example.level, patterns=ctx.patterns, cards=ctx.cards,
                  lexicon=ctx.lexicon, spelling=ctx.spelling)
    if t.type == "topic":
        return catalog.check_topic(example.data, _pieces(example.pieces), ctx)
    if t.type == "grammar_card":
        return catalog.check_card(example.data, _pieces(example.pieces), ctx)
    report = catalog.check_piece(t.type, t.v, example.data, ctx)
    if report.ok and example.context is not None and "pieces" in example.context:
        beside = _pieces(example.context["pieces"])
        for piece in beside:
            inner = catalog.check_piece(piece.type, piece.v, piece.data, ctx)
            if not inner.ok:
                return inner.under("context")
        report += checks.check_pointers(
            Piece(type=t.type, v=t.v, data=example.data), beside,
            topic_meta=catalog.versions["topic", 1].meta, ctx=ctx)
    return report


def refused_as_said(report: Report, error: Json) -> bool:
    """Whether an invalid example was refused for the reason it gives."""
    for issue in report.errors:
        if error["by"] == "schema" and issue.rule != checks.SCHEMA_RULE:
            continue
        if error["by"] == "rule" and issue.rule != error["rule"]:
            continue
        if "path" in error and issue.path != error["path"]:
            continue
        if error.get("contains", "") in issue.message:
            return True
    return False


def examples_problems(catalog: Catalog, t: TypeVersion, ctx: Context) -> list[str]:
    out = []
    valid, invalid = t.examples("valid"), t.examples("invalid")
    for example in valid:
        report = example_report(catalog, t, example, ctx)
        if not report.ok:
            out.append(f"examples/valid/{example.name}: refused: "
                       + "; ".join(f"{i.rule} {i.path}: {i.message}" for i in report.errors))
        if example.error is not None:
            out.append(f"examples/valid/{example.name}: a valid example names no error")
    for example in invalid:
        if example.error is None or example.error.get("by") not in ("schema", "rule"):
            out.append(f"examples/invalid/{example.name}: needs `error` with `by`: schema or rule")
            continue
        report = example_report(catalog, t, example, ctx)
        if report.ok:
            out.append(f"examples/invalid/{example.name}: accepted")
        elif not refused_as_said(report, example.error):
            out.append(f"examples/invalid/{example.name}: refused, but not as it says "
                       f"({json.dumps(example.error, ensure_ascii=False)}): "
                       + "; ".join(f"{i.rule} {i.path}: {i.message}" for i in report.errors))
    depth = t.meta.get("depth", "full")
    if depth == "full":
        if len(valid) < (4 if t.composition else 5):
            out.append(f"full depth: at least five valid examples (it has {len(valid)})")
        if len(invalid) < 3:
            out.append(f"full depth: invalid examples for the likely mistakes (it has {len(invalid)})")
        # (The course's levels.)
        wanted = [lv for lv in t.meta.get("levels", checks.CARD_LEVELS)
                  if lv in checks.CARD_LEVELS]
        if missing := [lv for lv in wanted if lv not in {e.level for e in valid}]:
            out.append(f"full depth: no valid example for {', '.join(missing)}")
    elif not valid:
        out.append("at least one valid example")
    return out


# ---- One type version, and the whole --------------------------------------------------

def type_problems(catalog: Catalog, t: TypeVersion, ctx: Context) -> list[str]:
    out = [f"schema.json: {p}" for p in schema_problems(t.schema)]
    if not t.composition and not TYPE_NAME.match(t.type):
        out.append(f"the name {t.type} isn't a type name")
    if (t.meta.get("type"), t.meta.get("v")) != t.key:
        out.append("meta.json names another type or version than its folder")
    named = [r["name"] for r in t.meta.get("rules", [])]
    if len(set(named)) != len(named):
        out.append("meta.json: a rule is named twice")
    if t.composition:
        written = (checks.topic_rules_implemented() if t.type == "topic"
                   else checks.card_rules_implemented())
    else:
        out += [f"meta.json: {i.path or '/'}: {i.message}"
                for i in checks.structure(META, t.meta)]
        written = checks.implemented(t.type, t.v)
        if any(r["scope"] != "piece" for r in t.meta.get("rules", [])):
            out.append("meta.json: a type's own rules are of scope `piece` "
                       "(composition rules are the topic's)")
    if missing := sorted(set(named) - written):
        out.append(f"rules named in meta.json but not written in checks.py: {', '.join(missing)}")
    if extra := sorted(written - set(named)):
        out.append(f"rules written in checks.py but not named in meta.json: {', '.join(extra)}")
    for name in ("template.json", "CHANGELOG.md"):
        if not (t.folder / name).is_file():
            out.append(f"{name} is missing")
    if (t.folder / "template.json").is_file():
        template = t.template
        report = (Report(tuple(checks.structure(t.schema, template))) if t.composition
                  else catalog.check_piece(t.type, t.v, template, ctx))
        if not report.ok:
            out.append("template.json isn't valid: "
                       + "; ".join(f"{i.path}: {i.message}" for i in report.errors))
    if (t.folder / "CHANGELOG.md").is_file() and f"## v{t.v}" not in (
            t.folder / "CHANGELOG.md").read_text(encoding="utf-8"):
        out.append(f"CHANGELOG.md has no section for v{t.v}")
    return out + examples_problems(catalog, t, ctx)


def index_of(root: Path, versions: dict[tuple[str, int], TypeVersion],
             old: Json | None = None) -> Json:
    """catalog.json as it should be: every type version with what its files
    say and its schema's hash; `status` and `revision` are kept from `old`
    (they are set by hand: catalog/README.md)."""
    kept = {(r["type"], r["v"]): r for r in (old or {}).get("types", [])
            + (old or {}).get("compositions", [])}
    types, compositions = [], []
    for type_, v, _ in folders(root):
        t = versions[type_, v]
        before = kept.get((type_, v), {})
        row = {"type": type_, "v": v, "status": before.get("status", "active"),
               "revision": before.get("revision", 1), "schema_hash": t.schema_hash}
        if t.composition:
            compositions.append(row)
        else:
            row |= {"category": t.meta["category"], "binding": t.meta["binding"],
                    "depth": t.meta["depth"]}
            types.append(row)
    return {"format": FORMAT, "hash": files_hash(root),
            "lexicon_hash": files_hash(root, lexicon=True), "types": types,
            "compositions": compositions}


def problems(catalog: Catalog, ctx: Context = Context()) -> dict[str, list[str]]:
    """Everything wrong with the catalog, by where; empty: nothing."""
    out: dict[str, list[str]] = {}
    for t in catalog.versions.values():
        if found := type_problems(catalog, t, ctx):
            out[t.name] = found
    top = []
    if catalog.index != index_of(catalog.root, catalog.versions, catalog.index):
        top.append("catalog.json is out of date: run scripts/pieces_catalog.py index")
    for row in catalog.index.get("types", []) + catalog.index.get("compositions", []):
        if row["status"] not in ("active", "deprecated", "retired"):
            top.append(f"{row['type']}@{row['v']}: status {row['status']}")
    named = [r["name"] for r in catalog.common_rules]
    if set(named) != set(checks.COMMON_RULES):
        top.append("common.json's rules aren't the ones written in checks.py")
    if {r["name"] for r in catalog.common.get("source_rules", [])} != set(checks.SOURCE_RULES):
        top.append("common.json's source rules aren't the ones written in checks.py")
    licences = catalog.common.get("licences", {})
    for name in licences.get("names", []):
        if checks.licence_family(name, licences.get("families", {})) is None:
            top.append(f"the licence {name} belongs to no family")
    for name in COMPOSITIONS:
        if (name, 1) not in catalog.versions:
            top.append(f"{name}/v1 is missing")
    if top:
        out["catalog"] = top
    return out
