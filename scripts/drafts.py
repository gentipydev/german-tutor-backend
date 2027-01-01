"""What waits for approval (content/drafts/): grammar cards, exercises, units.

    uv run python scripts/drafts.py show              # what there is
    uv run python scripts/drafts.py show KEY          # one, all of it, to read
    uv run python scripts/drafts.py lint              # hold them to every rule
    uv run python scripts/drafts.py approve KEY       # move one to the live content's files

KEY is a card's pattern (`phrase.es_gibt`) or a unit (`wohnen`), which comes with
the rules it brings. `approve` changes files only, nothing in a database: it says
what to do next. Until then no learner sees any of it (app/grammar/drafts.py)."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.brain.catalog import CATALOG, DRAFTS  # noqa: E402
from app.grammar import drafts  # noqa: E402
from app.grammar.path import load  # noqa: E402
from app.learners.schemas import CefrLevel  # noqa: E402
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
        case "grammar.place":
            return "\n".join(
                f"      ({data['thing']}, {data['place']}, {data['relation']}) {data[part]['de']}"
                f"  |  {data[part]['en']}  |  {data[part]['show']['de']}"
                + (f"  <- asked for, by {data['ask']}" if part == data["answer"] else "")
                for part in ("into", "inside"))
        case "words":
            return "\n".join(
                f"      {f'{w['article']} ' if w.get('article') else ''}{w['de']}"
                f"{f', die {w['plural']}' if w.get('plural') else ''}  |  {w['en']}"
                + (f"  |  {w['example']['de']}" if "example" in w else "") for w in data["words"])
        case "dialogue":
            out = [f"      ({data['partner']['de']})"]
            for line in data["lines"]:
                who = "  " if line["who"] == "learner" else "P:"
                said = line.get("choices") or [line]
                out += [f"      {who} {s['de']}  |  {s['en']}" if n == 0 else
                        f"           not: {s['de']}" for n, s in enumerate(said)]
            return "\n".join(out)
        case "article":
            said = f"{data['article']} {data['noun']}"
        case "match":
            said = ", ".join(f"{p['de']} = {p['en']}" for p in data["pairs"])
        case "hear_pick":
            said = f"{data['line']} is heard  [{' / '.join(data['options'])}]"
        case "hear_build":
            said = f"{data['line']} is heard: {built(data['sentence'], data['tiles'])}"
        case "listen" | "grammar":
            said = data.get("pattern", "the dialogue, heard")
        case "grammar.endings":
            said = f"{data['word']}  " + ", ".join(
                f"{r['who']}: {r['form']}" for r in data["rows"])
        case "grammar.example":
            said = data["de"]
        case "grammar.scene":
            return "\n".join(
                f"      ({f['chip']}) {' '.join(w['t'] for w in f['words'])}  |  {f['en']}  |  "
                f"{f.get('show', {}).get('de', '')}" for f in data["frames"])
    return f"      {said}  |  {data.get('en', '')}  |  {why.get('de', '')}"


def show_unit(unit, whole: bool) -> None:
    fields, mission = unit.fields, unit.fields["course"]["mission"]
    print(f"\n{unit.id}  ({fields['level']}, unit {fields['course']['unit']})  "
          f"„{fields['title_de']}“  {len(unit.pieces)} steps, with "
          f"{', '.join(drafts.rules_of(unit.id)) or 'no rule of its own'}")
    if not whole:
        return
    print(f"   {fields['title_en']}\n   {fields['blurb_de']}  |  {fields['blurb_en']}")
    for piece in unit.pieces:
        print(f"   {piece.id}:\n{told(piece.type, piece.data)}")
    role = mission["role"]
    print(f"   the role play: {role['m']} / {role['f']}  |  {role['en']}\n"
          f"      {mission['situation']['de']}  |  {mission['situation']['en']}")
    print("\n".join(f"      {p['de']}  |  {p['en']}" for p in mission["phrases"]))
    print("\n".join(f"      ({who}) {said}" for who, said in mission["opening"].items()))


def show(key: str | None) -> int:
    for unit in drafts.units():
        if key in (None, unit.id):
            show_unit(unit, key is not None)
    for d in drafts.drafts():
        if key not in (None, d.key):
            continue
        pattern = DRAFTS.get(d.key) or CATALOG[d.key]
        kind = "new" if d.new else "more exercises" if d.more else "a fuller version"
        print(f"\n{d.key}  ({pattern.min_level}, {kind})  "
              f"„{pattern.label_de}“  {len(d.practice)} exercises")
        if key is None:
            continue
        if d.more:
            for p in d.practice:
                print(f"   practice at {p['level']} ({p['type']}):\n{told(p['type'], p['data'])}")
            continue
        if d.new:
            print(f"   notebook: {pattern.description_de}")
        print(f"   rule: {d.card.fields['rule_de']}\n   in English: {d.card.fields['rule_en']}")
        for piece in d.card.pieces:
            print(f"   {piece.role}:\n{told(piece.type, piece.data)}")
        for level in CefrLevel:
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
    if any(u.id == key for u in drafts.units()):
        rules = drafts.rules_of(key)
        files = drafts.approve_unit(key)
        source = BRAIN.read_text(encoding="utf-8")
        for rule in rules:
            if rule in DRAFTS:
                source = drafts.without_mark(source, rule)
        BRAIN.write_text(source, encoding="utf-8")
        print("\n".join([
            "moved to " + ", ".join(files), "",
            "Next (content/drafts/README.md has more):",
            "1. renew what the tests know of the live content: the numbers of units, pieces, "
            "cards and patterns, and the recorded answers",
            f"2. uv run python scripts/pieces.py seed --name unit_{key}, then uv run pytest",
            "3. that migration on the hosted database, then the backend",
            "4. for each of its rules: uv run python scripts/pieces.py import "
            "content/practice/RULE.jsonl --batch RULE --db hosted, then publish --batch RULE"]))
        return 0
    new = any(d.new for d in drafts.drafts() if d.key == key)
    more = any(d.more for d in drafts.drafts() if d.key == key)
    files = drafts.approve(key)
    if more:
        print("\n".join([
            "moved to " + files[0], "",
            "Next (content/drafts/README.md has more):",
            "1. uv run pytest",
            f"2. uv run python scripts/pieces.py import content/practice/{key}.jsonl "
            f"--batch {key} --db hosted",
            f"3. uv run python scripts/pieces.py publish --batch {key} --db hosted",
            "   (a type that is new needs its migration, the backend and the app out first)"]))
        return 0
    if key in DRAFTS:
        BRAIN.write_text(drafts.without_mark(BRAIN.read_text(encoding="utf-8"), key),
                         encoding="utf-8")
    name = "grammar_" + key.replace(".", "_")
    print("\n".join([
        "moved to " + " and ".join(files), "",
        "Next (content/drafts/README.md has more):",
        "1. renew what the tests know of the live content: " + (
            "the numbers of cards and patterns, and " if new else "") + "the recorded answers",
        f"2. uv run python scripts/pieces.py seed --name {name}, then uv run pytest",
        "3. that migration on the hosted database, then the backend",
        f"4. uv run python scripts/pieces.py import content/practice/{key}.jsonl "
        f"--batch {key} --db hosted",
        f"5. uv run python scripts/pieces.py publish --batch {key} --db hosted"]))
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
        p.error("approve needs a card's pattern or a unit's id")
    return approve(args.key)


if __name__ == "__main__":
    sys.exit(main())
