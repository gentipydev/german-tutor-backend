"""The grammar cards that wait for approval (content/drafts/).

    uv run python scripts/drafts.py show              # what there is
    uv run python scripts/drafts.py show KEY          # one, all of it, to read
    uv run python scripts/drafts.py lint              # hold them to every rule
    uv run python scripts/drafts.py approve KEY       # move one to the live content's files

`approve` changes files only, nothing in a database: it says what to do next.
Until then no learner sees any of it (app/grammar/drafts.py)."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.brain.catalog import CATALOG, DRAFTS  # noqa: E402
from app.grammar import drafts  # noqa: E402
from app.grammar.path import load  # noqa: E402
from app.pieces.checks import built  # noqa: E402
from app.pieces.content import repo_cards  # noqa: E402

BRAIN = Path(__file__).resolve().parents[1] / "app" / "brain" / "catalog.py"


def told(type_: str, data: dict) -> str:
    """One piece, on a line."""
    why = data.get("show") or data.get("why") or {}
    match type_:
        case "gap":
            said = f"{data['sentence']}  [{' / '.join(data['options'])}]"
        case "build":
            said = f"{built(data['sentence'], data['tiles'])}  (built from: {data['sentence']})"
        case "choice":
            said = f"{data['prompt']}  [{' / '.join(data['options'])}]"
        case "grammar.change":
            said = f"{data['prompt']}  " + " -> ".join(
                " ".join(w["t"] for w in data[part]) for part in ("from", "to"))
        case "grammar.sort":
            said = f"{data['prompt']}  " + ", ".join(
                f"{i['de']} = {data['columns'][i['column']]['de']}" for i in data["items"])
        case "grammar.example":
            said = data["de"]
        case "grammar.scene":
            return "\n".join(
                f"      ({f['chip']}) {' '.join(w['t'] for w in f['words'])}  |  {f['en']}  |  "
                f"{f.get('show', {}).get('de', '')}" for f in data["frames"])
    return f"      {said}  |  {data.get('en', '')}  |  {why.get('de', '')}"


def show(key: str | None) -> int:
    for d in drafts.drafts():
        if key not in (None, d.key):
            continue
        pattern = DRAFTS.get(d.key) or CATALOG[d.key]
        print(f"\n{d.key}  ({pattern.min_level}, {'new' if d.new else 'a fuller version'})  "
              f"„{pattern.label_de}“  {len(d.practice)} exercises")
        if key is None:
            continue
        if d.new:
            print(f"   notebook: {pattern.description_de}")
        print(f"   rule: {d.card.fields['rule_de']}\n   in English: {d.card.fields['rule_en']}")
        for piece in d.card.pieces:
            print(f"   {piece.role}:\n{told(piece.type, piece.data)}")
        for level in ("A0", "A1", "A2"):
            if lines := [p for p in d.practice if p["level"] == level]:
                print(f"   practice at {level}:")
                for p in lines:
                    print(told(p["type"], p["data"]))
    return 0


def lint() -> int:
    from scripts.grammar_path import units

    report = drafts.check_all(load(), units(), [c.pattern_key for c in repo_cards()])
    for kind, issues in (("wrong", report.errors), ("a look", report.warnings)):
        for i in issues:
            print(f"{kind}: {i.path}: {i.message} ({i.rule})")
    print(f"{len(report.errors)} wrong, {len(report.warnings)} worth a look")
    return 1 if report.errors else 0


def approve(key: str) -> int:
    new = key in DRAFTS
    files = drafts.approve(key)
    if new:
        BRAIN.write_text(drafts.without_mark(BRAIN.read_text(encoding="utf-8"), key),
                         encoding="utf-8")
    print("\n".join(["moved to " + " and ".join(files), "", "Next:"] + [
        f"{n}. {what}" for n, what in enumerate([
            "uv run pytest tests/test_grammar.py tests/test_grammar_checks.py "
            "tests/test_brain_sql.py: the numbers of cards and patterns in them go up"
            if new else "uv run pytest tests/test_grammar.py",
            "uv run python scripts/pieces.py seed --name grammar_" + key.replace(".", "_"),
            "the migration that writes, then the backend",
            f"uv run python scripts/pieces.py import content/practice/{key}.jsonl "
            f"--batch {key} --db hosted",
            f"uv run python scripts/pieces.py publish --batch {key} --db hosted"], 1)]))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["show", "lint", "approve"])
    p.add_argument("key", nargs="?")
    args = p.parse_args()
    if args.command == "show":
        return show(args.key)
    if args.command == "lint":
        return lint()
    if not args.key:
        p.error("approve needs a card's key")
    return approve(args.key)


if __name__ == "__main__":
    sys.exit(main())
