"""Grammar that waits for approval (content/drafts/): cards nobody can see yet,
fuller versions of two that are there, and the exercises of both.

- `grammar/<pattern>.json`: a card, as in content/grammar.
- `practice/<pattern>.jsonl`: its exercises, one piece to a line, as an import
  reads them (catalog/IMPORT.md). Without a card beside it: more exercises for
  a card that is live and stays as it is.
- `path.json`: where a new card's rule goes on the path (content/path.json).

Nothing that serves, seeds or delivers reads this folder. A new rule's pattern
is marked `draft` in the brain's catalog, which keeps it out of `CATALOG`: no
prompt, notebook or card knows of it. Here is only what holds the drafts to the
same rules as the content that is live, and what approving one does
(scripts/drafts.py)."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.brain.catalog import CATALOG, DRAFTS
from app.grammar import checks
from app.grammar.path import Step, step_of
from app.pieces import importer
from app.pieces.catalog import Catalog, catalog
from app.pieces.checks import Context, Issue, Piece, Report, built
from app.pieces.content import ORDER, RepoCard, card_of

Json = dict[str, Any]
CONTENT = Path(__file__).resolve().parents[2] / "content"
FOLDER = "drafts"


@dataclass(frozen=True)
class Draft:
    """One card, and what comes with it."""

    card: RepoCard
    practice: tuple[Json, ...]  # its lines, read
    lines: tuple[str, ...]  # the same as they stand in the file
    # Only exercises: the card is the live one, as it is.
    more: bool = False

    @property
    def key(self) -> str:
        return self.card.pattern_key

    @property
    def new(self) -> bool:
        """A rule that has no card yet; else a fuller version of one, or more
        exercises for one (`more`)."""
        return self.key in DRAFTS


@dataclass(frozen=True)
class Place:
    """Where a new rule goes on the path: its step, before another's."""

    step: Step
    before: str


def drafts(root: Path = CONTENT) -> tuple[Draft, ...]:
    out = []
    for n, file in enumerate(sorted((root / FOLDER / "grammar").glob("*.json"))):
        raw = json.loads(file.read_text(encoding="utf-8"))
        if raw["pattern_key"] != file.name.removesuffix(".json"):
            raise ValueError(f"{file.name} holds the card {raw['pattern_key']!r}")
        lines = tuple((root / FOLDER / "practice" / f"{raw['pattern_key']}.jsonl")
                      .read_text(encoding="utf-8").splitlines())
        out.append(Draft(card_of(raw, n), tuple(json.loads(line) for line in lines), lines))
    # Exercises alone: for the card that is live.
    cards = {d.key for d in out}
    for file in sorted((root / FOLDER / "practice").glob("*.jsonl")):
        key = file.name.removesuffix(".jsonl")
        if key in cards:
            continue
        live = root / "grammar" / f"{key}.json"
        if not live.is_file():
            raise ValueError(f"{file.name}: exercises for {key!r}, which has no card")
        lines = tuple(file.read_text(encoding="utf-8").splitlines())
        out.append(Draft(card_of(json.loads(live.read_text(encoding="utf-8")), len(out)),
                         tuple(json.loads(line) for line in lines), lines, more=True))
    return tuple(out)


def places(root: Path = CONTENT) -> tuple[Place, ...]:
    path = root / FOLDER / "path.json"
    raw = json.loads(path.read_text(encoding="utf-8"))["steps"] if path.is_file() else []
    return tuple(Place(step_of({k: v for k, v in s.items() if k != "before"}), s["before"])
                 for s in raw)


def with_drafts(steps: Sequence[Step], new: Sequence[Place]) -> list[Step]:
    """The path as it is once every draft is approved."""
    out = list(steps)
    for place in new:
        at = [s.pattern for s in out].index(place.before)
        out.insert(at, place.step)
    return out


# ---- Checks ----------------------------------------------------------------------------

def context(known: Catalog | None = None) -> Context:
    """What the checks may know: as for the content that is live, and the
    drafts' own patterns."""
    known = known or catalog()
    every = CATALOG | DRAFTS
    return Context(patterns={k: (p.min_level.value if p.min_level else None)
                             for k, p in every.items()},
                   cards=frozenset(every), lexicon=dict(known.nouns()), spelling=known.words())


def german(type_: str, data: Json) -> list[str]:
    """The German sentences of a piece, whole."""
    match type_:
        case "gap":
            return [data["sentence"].replace("___", data["options"][0])]
        case "build":
            return [built(data["sentence"], data["tiles"])]
        case "choice":
            return [data["options"][0]]
        case "grammar.change":
            return [" ".join(w["t"] for w in data[part]) for part in ("from", "to")]
        case "grammar.place":
            return [data[part]["de"] for part in ("into", "inside")]
        case "grammar.scene":
            return [" ".join(w["t"] for w in f["words"]) for f in data["frames"]]
        case "grammar.example":
            return [data["de"]]
        case "grammar.sort":
            return [" ".join(i["de"] for i in data["items"])]
    return []


def check(draft: Draft, steps: Sequence[Step], known: Catalog | None = None) -> Report:
    """A draft held to every rule its card and its exercises meet once they are
    live, and to its level: a sentence that needs a rule the learner meets later
    is a warning (this can only be seen by a few words)."""
    known, ctx = known or catalog(), context(known)
    report = known.check_card(draft.card.fields, [
        Piece(type=p.type, data=p.data, id=p.id, role=p.role) for p in draft.card.pieces],
        ctx).under(draft.key)
    found = importer.read(draft.lines, f"draft-{draft.key}", known, ctx=ctx)
    errors, warnings = [], []
    for line in found.lines:
        where = f"{draft.key} practice {line.number}"
        errors += [Issue("as_an_import", where, text) for text in line.errors]
        warnings += [Issue("as_an_import", where, text) for text in line.warnings]
        if line.duplicate_of:
            errors.append(Issue("each_exercise_once", where, f"It is {line.duplicate_of} again."))
        row = line.row or {}
        if row.get("pattern_key") != draft.key or "practice" not in row.get("tags", ()):
            errors.append(Issue("practice_of_its_rule", where,
                                f"It names {draft.key} and is tagged practice."))
    learnt = {s.pattern: s.level for s in steps}
    pieces = [(p.type, p.data, learnt.get(draft.key)) for p in draft.card.pieces] + [
        (p["type"], p["data"], p["level"]) for p in draft.practice]
    for type_, data, level in pieces:
        for text in german(type_, data):
            for rule, words in checks.marks_in(text):
                if rule != draft.key and rule in learnt and checks.above(learnt[rule], level):
                    warnings.append(Issue("nothing_above_its_level", draft.key,
                                          f"„{text}“ ({level}): „{words}“ is {rule}, learnt at "
                                          f"{learnt[rule]}."))
    return report + Report(tuple(errors), tuple(warnings))


def check_all(steps: Sequence[Step], units: Sequence[checks.Unit], cards: Sequence[str],
              root: Path = CONTENT) -> Report:
    """Every draft, and the path with them on it."""
    all_, new = drafts(root), places(root)
    path = with_drafts(steps, new)
    report = checks.path_report(path, cards, units, drafts=[d.key for d in all_ if d.new])
    if {p.step.pattern for p in new} != {d.key for d in all_ if d.new} or (
            {d.key for d in all_ if d.new} != set(DRAFTS)):
        report += Report((Issue("a_place_for_every_draft", "content/drafts",
                                "A new rule has a pattern marked draft, a card, exercises and "
                                "a step in content/drafts/path.json."),))
    practice = checks.Practice()
    for d in all_:
        report += check(d, path)
        for piece in d.practice:
            practice.add(d.key, piece["level"])
    return report + checks.practice_report(path, practice, [d.key for d in all_ if d.new])


# ---- Approving one ---------------------------------------------------------------------

_DRAFT = re.compile(r",?\s*\bdraft=True\b")


def without_mark(source: str, key: str) -> str:
    """app/brain/catalog.py with `key` no longer a draft."""
    start = source.index(f'MistakePattern("{key}"')
    end = source.find("MistakePattern(", start + 1)
    end = len(source) if end < 0 else end
    entry, n = _DRAFT.subn("", source[start:end], count=1)
    if n != 1:
        raise ValueError(f"{key} isn't marked as a draft in the brain's catalog")
    return source[:start] + entry + source[end:]


def approve(key: str, root: Path = CONTENT) -> list[str]:
    """Moves a draft to where the content that is live has its files: the card to
    grammar/, its exercises to practice/, its step to path.json; exercises alone
    to the end of practice/. Files only: what is said back is what is left to do.
    (The mark in the brain's catalog is `without_mark`'s.)"""
    folder = root / FOLDER
    card, practice = folder / "grammar" / f"{key}.json", folder / "practice" / f"{key}.jsonl"
    if not card.is_file():
        if not practice.is_file() or not (root / "grammar" / card.name).is_file():
            raise ValueError(f"there is no draft {key}")
        # More exercises for a card that is live: they come after those it has.
        (root / "practice").mkdir(exist_ok=True)
        live = root / "practice" / practice.name
        before = live.read_text(encoding="utf-8") if live.is_file() else ""
        live.write_text(before + practice.read_text(encoding="utf-8"), encoding="utf-8")
        practice.unlink()
        return [f"content/practice/{practice.name}"]
    order_file, path_file, drafts_file = (
        root / "grammar" / ORDER, root / "path.json", folder / "path.json")
    order = json.loads(order_file.read_text(encoding="utf-8"))
    if key not in order:
        waiting = json.loads(drafts_file.read_text(encoding="utf-8"))
        [step] = [s for s in waiting["steps"] if s["pattern"] == key]
        before = step.pop("before")
        lines = path_file.read_text(encoding="utf-8").splitlines(keepends=True)
        at = next(n for n, line in enumerate(lines) if f'"pattern": "{before}"' in line)
        lines.insert(at, "  " + json.dumps(step, ensure_ascii=False) + ",\n")
        path_file.write_text("".join(lines), encoding="utf-8")
        waiting["steps"] = [s for s in waiting["steps"] if s["pattern"] != key]
        drafts_file.write_text(_rows("steps", waiting["steps"]), encoding="utf-8")
        # (A level's cards stand together: before the first of a later one.)
        every = CATALOG | DRAFTS
        later = [k for k in order
                 if checks.above(every[k].min_level, every[key].min_level)]
        order.insert(order.index(later[0]) if later else len(order), key)
        order_file.write_text(json.dumps(order, indent=1) + "\n", encoding="utf-8")
    (root / "practice").mkdir(exist_ok=True)
    card.replace(root / "grammar" / card.name)
    practice.replace(root / "practice" / practice.name)
    return [f"content/grammar/{card.name}", f"content/practice/{practice.name}"]


def _rows(name: str, rows: list[Json]) -> str:
    """A list with one row to a line, as content/path.json has it."""
    if not rows:
        return json.dumps({name: []}) + "\n"
    inner = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in rows)
    return f'{{\n "{name}": [\n{inner}\n ]\n}}\n'
