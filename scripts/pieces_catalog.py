"""The catalog's own tool (catalog/README.md).

    uv run python scripts/pieces_catalog.py lint     # is everything in catalog/ right?
    uv run python scripts/pieces_catalog.py index    # rewrite catalog.json (hashes; keeps status and revision)
    uv run python scripts/pieces_catalog.py migration            # write `piece_types` into its newest migration
    uv run python scripts/pieces_catalog.py migration --check    # exit 1 if that migration is out of date
    uv run python scripts/pieces_catalog.py migration --new NAME # a new migration with the catalog as it is now
    uv run python scripts/pieces_catalog.py sync APP             # copy the catalog into the app repo (APP: its folder)
    uv run python scripts/pieces_catalog.py sync APP --check     # exit 1 if the app's copy isn't this catalog

`lint` exits 1 when something is wrong and says what, by type. Run `index`
after any change to a file of the catalog, then `lint`, then `migration`.

`piece_types` in the database is a copy of catalog/, written only by these
migrations. Until a migration has been pushed to the hosted database,
`migration` rewrites its block; **once it has been pushed, a change to the
catalog needs `migration --new NAME`** (a new file: the same upsert, which
changes only the rows that differ).

The app keeps a read-only copy in its own `catalog/` (what its registry is
held to, and the examples its conformance tests and gallery show): the
types, the compositions, common.json, catalog.json and the README. Not the
lexicon (only the checks read it), the import sample or the guides."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.brain.catalog import CATALOG  # noqa: E402
from app.pieces import lint as linting  # noqa: E402
from app.pieces.catalog import ROOT, load  # noqa: E402
from app.pieces.checks import Context  # noqa: E402
from app.pieces.sql import CATALOG_BEGIN, CATALOG_END, types_sql  # noqa: E402

MIGRATIONS = Path(__file__).resolve().parents[1] / "supabase" / "migrations"


def context(root: Path = ROOT) -> Context:
    """What the catalog's own checks may know: the brain's patterns and the
    nouns of catalog/lexicon/."""
    nouns = json.loads((root / "lexicon" / "nouns.json").read_text(encoding="utf-8"))["nouns"]
    return Context(
        patterns={key: (p.min_level.value if p.min_level else None)
                  for key, p in CATALOG.items()},
        lexicon={noun: frozenset(articles) for noun, articles in nouns.items()})


def index(root: Path = ROOT) -> int:
    path = root / "catalog.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if old is None:
        path.write_text('{"format": 1, "hash": "", "types": [], "compositions": []}\n')
    catalog = load(root)
    new = linting.index_of(root, catalog.versions, old)
    path.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"catalog.json: {len(new['types'])} type versions, "
          f"{len(new['compositions'])} compositions, hash {new['hash']}")
    return 0


def lint(root: Path = ROOT) -> int:
    catalog = load(root)
    found = linting.problems(catalog, context(root))
    for where, lines in found.items():
        print(f"{where}:")
        for line in lines:
            print(f"  - {line}")
    if found:
        print(f"\n{sum(map(len, found.values()))} problems in {len(found)} places")
        return 1
    examples = sum(len(t.examples("valid")) + len(t.examples("invalid"))
                   for t in catalog.versions.values())
    print(f"the catalog is right: {len(catalog.types())} type versions, "
          f"{len(catalog.versions) - len(catalog.types())} compositions, "
          f"{examples} examples, hash {catalog.hash}")
    return 0


def newest_catalog_migration(folder: Path = MIGRATIONS) -> Path:
    """The newest migration that holds the catalog's block."""
    found = [p for p in sorted(folder.glob("*.sql"))
             if CATALOG_BEGIN in p.read_text(encoding="utf-8")]
    if not found:
        raise SystemExit("no migration holds the catalog's block")
    return found[-1]


def migration(check: bool = False, new: str | None = None, root: Path = ROOT,
              folder: Path = MIGRATIONS, stamp: str | None = None) -> int:
    block = types_sql(load(root))
    if new is not None:
        from datetime import UTC, datetime

        stamp = stamp or datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        path = folder / f"{stamp}_{new}.sql"
        path.write_text(
            f"-- The piece catalog: `piece_types` as catalog/ is now ({new}).\n"
            "--\n"
            "-- Written by scripts/pieces_catalog.py migration --new. An upsert: only the\n"
            "-- type versions that differ change. Say here what changed and why, and the\n"
            "-- way back (the upsert of the catalog as it was: check out that commit and\n"
            "-- run the same command).\n\n" + block, encoding="utf-8")
        print(f"wrote {path.name}")
        return 0
    path = newest_catalog_migration(folder)
    text = path.read_text(encoding="utf-8")
    start = text.index(CATALOG_BEGIN)
    end = text.index(CATALOG_END) + len(CATALOG_END) + 1
    wanted = text[:start] + block + text[end:]
    if check:
        same = wanted == text
        print(f"{path.name} {'matches' if same else 'is out of date with'} catalog/"
              + ("" if same else ": run scripts/pieces_catalog.py migration "
                 "(or --new NAME if it was pushed)"))
        return 0 if same else 1
    path.write_text(wanted, encoding="utf-8")
    print(f"wrote the catalog into {path.name}")
    return 0


def copied(root: Path = ROOT) -> dict[str, bytes]:
    """What the app's copy holds: every file by its path in the catalog."""
    from app.pieces.catalog import COMPOSITIONS

    out = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        top = rel.split("/", 1)[0]
        if path.is_file() and (top in ("types", *COMPOSITIONS)
                               or rel in ("catalog.json", "common.json", "README.md")):
            out[rel] = path.read_bytes()
    return out


def sync(app: Path, check: bool = False, root: Path = ROOT) -> int:
    target = app / "catalog"
    wanted = copied(root)
    have = {p.relative_to(target).as_posix(): p.read_bytes()
            for p in sorted(target.rglob("*")) if p.is_file()} if target.is_dir() else {}
    if check:
        same = have == wanted
        print(f"the app's catalog is {'this one' if same else 'NOT this one'}"
              + ("" if same else ": run scripts/pieces_catalog.py sync " + str(app)))
        return 0 if same else 1
    if target.is_dir():
        import shutil

        shutil.rmtree(target)
    for rel, data in wanted.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    print(f"copied {len(wanted)} files into {target} (catalog hash {load(root).hash})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["lint", "index", "migration", "sync"])
    parser.add_argument("app", nargs="?", help="sync: the app repo's folder")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--new", metavar="NAME")
    args = parser.parse_args()
    if args.command == "migration":
        return migration(check=args.check, new=args.new)
    if args.command == "sync":
        if not args.app:
            print("sync: give the app repo's folder")
            return 2
        return sync(Path(args.app), check=args.check)
    return {"lint": lint, "index": index}[args.command]()


if __name__ == "__main__":
    raise SystemExit(main())
