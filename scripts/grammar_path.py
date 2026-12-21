"""The grammar path of A0 to A2 (content/path.json), and the checks on what a
learner meets there and when (app/grammar/checks.py).

    uv run python scripts/grammar_path.py show      # the path, unit by unit
    uv run python scripts/grammar_path.py lint      # the path and the units: files only
    uv run python scripts/grammar_path.py lint --practice ../german-tutor-content/delivery/grammar
                                                    # and whether each rule has enough
                                                    # exercises in a delivery
    uv run python scripts/grammar_path.py lint --db local
                                                    # the same of what is live in a database
                                                    # (local or hosted; it only reads)

`lint` exits 1 when something is wrong, and says what."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.brain.catalog import CATALOG  # noqa: E402
from app.grammar import checks  # noqa: E402
from app.grammar.path import FILE, load  # noqa: E402
from app.pieces.checks import Report  # noqa: E402
from app.pieces.content import repo_cards, repo_topics  # noqa: E402


def units() -> list[checks.Unit]:
    return [checks.unit_of(t) for t in repo_topics() if t.fields["level"] in ("A0", "A1", "A2")]


def of_delivery(folder: Path) -> checks.Practice:
    """What a delivery of the content pipeline holds (catalog/IMPORT.md)."""
    out = checks.Practice()
    for file in sorted(folder.glob("*.jsonl")):
        for line in file.read_text(encoding="utf-8").splitlines():
            piece = json.loads(line)
            if "practice" in piece.get("tags", ()) and piece.get("pattern_key"):
                out.add(piece["pattern_key"], piece["level"])
    return out


async def of_database(db: str) -> checks.Practice:
    from sqlalchemy import text

    from app.core.db import read_only
    from scripts.pieces import store_for

    out = checks.Practice()
    async with read_only(store_for(db)._sessions)() as session:
        for rule, level, n in await session.execute(text(
                "select pattern_key, level::text, count(*) from public.grammar_practice_live "
                "group by 1, 2")):
            out.add(rule, level, n)
    return out


def lint(practice: checks.Practice | None = None) -> Report:
    steps = load()
    cards = {c.pattern_key for c in repo_cards()}
    phrases = checks.phrases_of(json.loads(FILE.read_text(encoding="utf-8"))["phrases"])
    report = checks.path_report(steps, cards, units()) + checks.units_report(
        units(), steps, phrases)
    if practice is not None:
        report += checks.practice_report(steps, practice)
    return report


def show() -> None:
    steps = load()
    for unit in units():
        print(f"\n{unit.level}  {unit.id}")
        for s in (s for s in steps if s.topic == unit.id):
            needs = f"   needs {', '.join(s.needs)}" if s.needs else ""
            print(f"    {'Grammatik' if s.station else 'then     '}  {s.pattern:30} "
                  f"{CATALOG[s.pattern].label_de}{needs}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["show", "lint"])
    p.add_argument("--practice", metavar="FOLDER", type=Path)
    p.add_argument("--db", choices=["local", "hosted"])
    args = p.parse_args()
    if args.command == "show":
        show()
        return 0
    practice = (of_delivery(args.practice) if args.practice is not None
                else asyncio.run(of_database(args.db)) if args.db is not None else None)
    report = lint(practice)
    for name, issues in (("wrong", report.errors), ("look at", report.warnings)):
        for issue in issues:
            print(f"{name}: {issue.path}: {issue.message} [{issue.rule}]")
    if not report.ok:
        print(f"\n{len(report.errors)} things are wrong")
        return 1
    counted = "" if practice is None else (
        f", {sum(sum(c.values()) for c in practice.counts.values())} exercises")
    print(f"the path is right: {len(load())} rules, {len(units())} units{counted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
