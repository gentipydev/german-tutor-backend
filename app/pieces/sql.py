"""The catalog and the repo's content as SQL, for migrations: written by
scripts/pieces_catalog.py (`piece_types`) and scripts/pieces.py (the seed).
Pure text: nothing here talks to a database."""

import json
from typing import Any

from app.pieces.catalog import Catalog

CATALOG_BEGIN = ("-- catalog: written by scripts/pieces_catalog.py migration from catalog/; "
                 "edit those, not this")
CATALOG_END = "-- end of catalog"


def text(value: str | None) -> str:
    """A SQL text literal (standard_conforming_strings: only ' is doubled)."""
    return "null" if value is None else "'" + value.replace("'", "''") + "'"


def jsonb(value: Any) -> str:
    return text(json.dumps(value, ensure_ascii=False)) + "::jsonb"


def types_sql(catalog: Catalog) -> str:
    """`piece_types` as the catalog's files say: every type version and
    composition upserted (a row that is the same is left alone, so
    `updated_at` only moves when something changed)."""
    rows = []
    listed = {(r["type"], r["v"]): r
              for r in catalog.index["types"] + catalog.index.get("compositions", [])}
    for key, t in catalog.versions.items():
        row = listed[key]
        category = "composition" if t.composition else t.meta["category"]
        rows.append(f"  ({text(t.type)}, {t.v}, {text(row['status'])}, {text(category)}, "
                    f"{jsonb(t.schema)}, {jsonb(t.meta)}, {row['revision']}, "
                    f"{text(t.schema_hash)})")
    return (
        f"{CATALOG_BEGIN}\n"
        f"-- catalog hash {catalog.hash}\n"
        "insert into public.piece_types\n"
        "  (type, v, status, category, schema, meta, revision, schema_hash)\n"
        "values\n" + ",\n".join(rows) + "\n"
        "on conflict (type, v) do update set\n"
        "  status = excluded.status, category = excluded.category, schema = excluded.schema,\n"
        "  meta = excluded.meta, revision = excluded.revision,\n"
        "  schema_hash = excluded.schema_hash\n"
        "where (public.piece_types.status, public.piece_types.category, public.piece_types.schema,\n"
        "       public.piece_types.meta, public.piece_types.revision,\n"
        "       public.piece_types.schema_hash)\n"
        "  is distinct from (excluded.status, excluded.category, excluded.schema, excluded.meta,\n"
        "                    excluded.revision, excluded.schema_hash);\n"
        f"{CATALOG_END}\n"
    )
