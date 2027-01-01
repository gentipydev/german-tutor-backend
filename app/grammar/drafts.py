"""Content that waits for approval (content/drafts/): grammar cards nobody can see
yet, fuller versions of cards that are there, the exercises of both, and units of
the course.

- `grammar/<pattern>.json`: a card, as in content/grammar.
- `practice/<pattern>.jsonl`: its exercises, one piece to a line, as an import
  reads them (catalog/IMPORT.md). Without a card beside it: more exercises for
  a card that is live and stays as it is.
- `topics/<id>.json`: a unit, as in content/topics.
- `path.json`: where a new card's rule goes on the path (content/path.json):
  `before` another's step, or, for the rules of a unit that waits itself, after
  all that is there, in this order. And the `phrases` that come with them.

Nothing that serves, seeds or delivers reads this folder. A new rule's pattern
is marked `draft` in the brain's catalog, which keeps it out of `CATALOG`: no
prompt, notebook or card knows of it. (One the tutor listens for already has no
mark: only its card is new.) Here is only what holds the drafts to the same rules
as the content that is live, and what approving one does (scripts/drafts.py). A
unit and the rules it brings are approved together: neither is right without the
other."""

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.brain.catalog import CATALOG, DRAFTS
from app.grammar import checks
from app.grammar.path import Step, step_of
from app.pieces import importer
from app.pieces.catalog import Catalog, catalog
from app.pieces.checks import Context, Issue, Piece, Report, built
from app.pieces.content import ORDER, RepoCard, RepoTopic, card_of, topic_of

Json = dict[str, Any]
CONTENT = Path(__file__).resolve().parents[2] / "content"
FOLDER = "drafts"


@dataclass(frozen=True)
class Draft:
    """One card, and what comes with it."""

    card: RepoCard
    practice: tuple[Json, ...]  # its lines, read
    lines: tuple[str, ...]  # the same as they stand in the file
    # A rule that has no card yet; else a fuller version of one, or
    new: bool = False
    # only exercises: the card is the live one, as it is.
    more: bool = False

    @property
    def key(self) -> str:
        return self.card.pattern_key


@dataclass(frozen=True)
class Place:
    """Where a new rule goes on the path: its step, before another's (None: after
    all that is there)."""

    step: Step
    before: str | None


def units(root: Path = CONTENT, known: Catalog | None = None) -> tuple[RepoTopic, ...]:
    """The units that wait, in the order of their level's course."""
    known = known or catalog()
    raws = []
    for file in (root / FOLDER / "topics").glob("*.json"):
        raw = json.loads(file.read_text(encoding="utf-8"))
        if raw["id"] != file.name.removesuffix(".json") or not raw.get("course"):
            raise ValueError(f"{file.name} holds the unit {raw['id']!r}, with its `course`")
        raws.append(raw)
    raws.sort(key=lambda raw: (raw["level"], raw["course"]["unit"]))
    return tuple(topic_of(raw, n, known) for n, raw in enumerate(raws))


def drafts(root: Path = CONTENT) -> tuple[Draft, ...]:
    out = []
    for n, file in enumerate(sorted((root / FOLDER / "grammar").glob("*.json"))):
        raw = json.loads(file.read_text(encoding="utf-8"))
        if raw["pattern_key"] != file.name.removesuffix(".json"):
            raise ValueError(f"{file.name} holds the card {raw['pattern_key']!r}")
        lines = tuple((root / FOLDER / "practice" / f"{raw['pattern_key']}.jsonl")
                      .read_text(encoding="utf-8").splitlines())
        out.append(Draft(card_of(raw, n), tuple(json.loads(line) for line in lines), lines,
                         new=not (root / "grammar" / file.name).is_file()))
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


def _path(file: Path) -> dict[str, list[Json]]:
    """A path file's rows: its steps and its phrases."""
    raw = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    return {"steps": raw.get("steps", []), "phrases": raw.get("phrases", [])}


def places(root: Path = CONTENT) -> tuple[Place, ...]:
    return tuple(Place(step_of({k: v for k, v in s.items() if k != "before"}), s.get("before"))
                 for s in _path(root / FOLDER / "path.json")["steps"])


def with_drafts(steps: Sequence[Step], new: Sequence[Place]) -> list[Step]:
    """The path as it is once every draft is approved."""
    out = list(steps)
    for place in new:
        at = len(out) if place.before is None else [s.pattern for s in out].index(place.before)
        out.insert(at, place.step)
    return out


# ---- Checks ----------------------------------------------------------------------------

def context(known: Catalog | None = None, level: str | None = None) -> Context:
    """What the checks may know: as for the content that is live, and the
    drafts' own patterns."""
    known = known or catalog()
    every = CATALOG | DRAFTS
    return Context(level=level, patterns={k: (p.min_level.value if p.min_level else None)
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
    mine = learnt.get(draft.key) or (CATALOG | DRAFTS)[draft.key].min_level
    pieces = [(p.type, p.data, mine) for p in draft.card.pieces] + [
        (p["type"], p["data"], p["level"]) for p in draft.practice]
    for type_, data, level in pieces:
        for text in german(type_, data):
            for rule, words in checks.marks_in(text):
                if rule != draft.key and rule in learnt and checks.above(learnt[rule], level):
                    warnings.append(Issue("nothing_above_its_level", draft.key,
                                          f"„{text}“ ({level}): „{words}“ is {rule}, learnt at "
                                          f"{learnt[rule]}."))
    return report + Report(tuple(errors), tuple(warnings))


def check_unit(unit: RepoTopic, known: Catalog | None = None) -> Report:
    """A unit that waits, held to every rule a topic meets once it is live."""
    known = known or catalog()
    return known.check_topic(unit.fields, [
        Piece(type=p.type, v=p.v, data=p.data, id=p.id, optional=p.optional, topic_id=p.topic_id)
        for p in unit.pieces], context(known, unit.fields["level"])).under(unit.id)


def check_all(steps: Sequence[Step], live: Sequence[checks.Unit], cards: Sequence[str],
              root: Path = CONTENT) -> Report:
    """Every draft, and the path and the units (`live`: those that are there) with them."""
    all_, new, waiting = drafts(root), places(root), units(root)
    path, rules = with_drafts(steps, new), {d.key for d in all_ if d.new}
    together = [*live, *map(checks.unit_of, waiting)]
    report = checks.path_report(path, cards, together, drafts=rules)
    report += checks.units_report(together, path, checks.phrases_of(
        _path(root / "path.json")["phrases"] + _path(root / FOLDER / "path.json")["phrases"]))
    for unit in waiting:
        report += check_unit(unit)
    if {p.step.pattern for p in new} != rules or set(DRAFTS) - rules or (
            rules - set(CATALOG) - set(DRAFTS)):
        report += Report((Issue("a_place_for_every_draft", "content/drafts",
                                "A new rule has a pattern in the brain's catalog (marked draft "
                                "if the tutor doesn't listen for it), a card, exercises and a "
                                "step in content/drafts/path.json."),))
    practice = checks.Practice()
    for d in all_:
        report += check(d, path)
        for piece in d.practice:
            practice.add(d.key, piece["level"])
    return report + checks.practice_report(path, practice, rules)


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


def rules_of(unit: str, root: Path = CONTENT) -> list[str]:
    """The rules that come with a unit that waits, in the path's order."""
    return [p.step.pattern for p in places(root) if p.step.topic == unit]


def _phrases(root: Path, go: Callable[[Json], bool]) -> None:
    """Moves the waiting phrases that `go` with what is approved."""
    live, waiting = root / "path.json", root / FOLDER / "path.json"
    there, here = _path(live), _path(waiting)
    moved = [p for p in here["phrases"] if go(p)]
    if moved:
        live.write_text(_rows(there | {"phrases": there["phrases"] + moved}), encoding="utf-8")
        waiting.write_text(_rows(here | {"phrases": [p for p in here["phrases"]
                                                     if p not in moved]}), encoding="utf-8")


def approve_unit(unit: str, root: Path = CONTENT) -> list[str]:
    """Moves a unit and the rules it brings to where the content that is live has its
    files: after every topic that is there, so that none of them gets another place. Files
    only, as `approve`."""
    file = root / FOLDER / "topics" / f"{unit}.json"
    if not file.is_file():
        raise ValueError(f"there is no draft {unit}")
    rules = rules_of(unit, root)
    (root / "topics").mkdir(exist_ok=True)
    file.replace(root / "topics" / file.name)
    order_file = root / "topics" / ORDER
    order = json.loads(order_file.read_text(encoding="utf-8"))
    order_file.write_text(json.dumps([*order, unit], ensure_ascii=False, indent=1) + "\n",
                          encoding="utf-8")
    moved = [f"content/topics/{file.name}"]
    for rule in rules:
        moved += approve(rule, root)
    _phrases(root, lambda p: p["unit"] == unit)
    return moved


def approve(key: str, root: Path = CONTENT) -> list[str]:
    """Moves a draft to where the content that is live has its files: the card to
    grammar/, its exercises to practice/, its step to path.json; exercises alone
    to the end of practice/. Files only: what is said back is what is left to do.
    (The mark in the brain's catalog is `without_mark`'s.)"""
    folder = root / FOLDER
    for place in places(root):
        if place.step.pattern == key and (folder / "topics" / f"{place.step.topic}.json").is_file():
            raise ValueError(f"{key} comes with the unit {place.step.topic}: approve that")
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
        there, waiting = _path(path_file), _path(drafts_file)
        [step] = [s for s in waiting["steps"] if s["pattern"] == key]
        before = step.pop("before", None)
        steps = there["steps"]
        steps.insert(len(steps) if before is None else
                     [s["pattern"] for s in steps].index(before), step)
        path_file.write_text(_rows(there), encoding="utf-8")
        waiting["steps"] = [s for s in waiting["steps"] if s["pattern"] != key]
        drafts_file.write_text(_rows(waiting), encoding="utf-8")
        _phrases(root, lambda p: p["rule"] == key)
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


def _rows(lists: dict[str, list[Json]]) -> str:
    """Lists with one row to a line, as content/path.json has them."""
    def rows(name: str, of: list[Json]) -> str:
        inner = ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in of)
        return f' "{name}": [\n{inner}\n ]' if of else f' "{name}": []'

    return "{\n" + ",\n".join(rows(*item) for item in lists.items()) + "\n}\n"
