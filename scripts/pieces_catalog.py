"""The catalog's own tool (catalog/README.md).

    uv run python scripts/pieces_catalog.py lint     # is everything in catalog/ right?
    uv run python scripts/pieces_catalog.py index    # rewrite catalog.json (hashes; keeps status and revision)

`lint` exits 1 when something is wrong and says what, by type. Run `index`
after any change to a file of the catalog, then `lint`."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.brain.catalog import CATALOG  # noqa: E402
from app.pieces import lint as linting  # noqa: E402
from app.pieces.catalog import ROOT, load  # noqa: E402
from app.pieces.checks import Context  # noqa: E402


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["lint", "index"])
    args = parser.parse_args()
    return {"lint": lint, "index": index}[args.command]()


if __name__ == "__main__":
    raise SystemExit(main())
