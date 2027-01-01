"""A small unit of B1, made up for the tests: nobody is ever taught it. From the catalog's
examples (catalog/topic/v1/examples/valid/b1_unit.json and its rule's card) it becomes what
a published unit is to the server: a topic with its pieces, a grammar card with practice,
and a step on the path. So the whole way is tested before the first real unit is there, and
stays tested whatever is written later: where it is put, it stands in the place of the real
units of B1 and of their rules.

    uv run python -m tests.b1_unit ../german-tutor-mobile

writes what an app that knows the course gets of it into that checkout's tests
(test/course/b1_unit.json): there it goes on to the page, to "Heute", the review and the
level's check."""

import json
import sys
from functools import cache
from pathlib import Path
from typing import Any

from app.grammar.cards import LiveCard, build_card, served_for
from app.grammar.path import Step, path_of, repo_path, step_of
from app.pieces.catalog import catalog
from app.pieces.content import RepoCard, RepoTopic, card_of, topic_of
from app.pieces.live import LiveTopic

UNIT, RULE = "probe_zelt", "relative.pronoun"
STEP = {"pattern": RULE, "level": "B1", "core": True, "unit": UNIT,
        "needs": ["word_order.verb_final", "case.accusative"]}
PHRASE = {"rule": "mood.konjunktiv", "unit": UNIT,
          "why": "„Könnten Sie …?“ and „Ich hätte lieber …“ are polite as a whole since A1."}
FIXTURE = Path("test") / "course" / "b1_unit.json"
Json = dict[str, Any]


def _example(path: str) -> Json:
    return json.loads((catalog().root / f"{path}.json").read_text(encoding="utf-8"))


def _file(example: str, name: str) -> Json:
    """An example as its file in content/ would be: each piece with its id."""
    raw, seen, pieces = _example(example), {}, []
    for piece in raw["pieces"]:
        seen[piece["type"]] = n = seen.get(piece["type"], 0) + 1
        pieces.append({"id": f"{name}.{piece['type']}.{n}"} | piece)
    return raw["data"] | {"pieces": pieces}


def unit_file() -> Json:
    return _file("topic/v1/examples/valid/b1_unit", UNIT)


def card_file() -> Json:
    return _file("grammar_card/v1/examples/valid/b1_with_a_scene", f"grammar.{RULE}")


@cache
def unit() -> RepoTopic:
    return topic_of(unit_file(), 1000, catalog())


@cache
def card() -> RepoCard:
    return card_of(card_file(), 1000)


def _words(text: str, ids: str) -> list[Json]:
    return [{"id": i, "t": t} for i, t in zip(ids.split(), text.split(), strict=True)]


def _end(at: int, word: str) -> Json:
    return {"sign": "place", "words": [{"at": at, "word": word, "tag": "Ende"}],
            "de": "Im Relativsatz steht das Verb am Ende.",
            "en": "In a relative clause the verb goes to the end."}


@cache
def practice() -> tuple[Json, ...]:
    """Two rounds and more, each exercise as its row in the database."""
    gap = [("Mein Nachbar, ___ dort steht, heißt Tom.", ("der", "den", "das"),
            "My neighbour, who is standing there, is called Tom."),
           ("Ich kenne eine Ärztin, ___ gut zuhört.", ("die", "der", "das"),
            "I know a doctor who listens well."),
           ("Der Film, ___ wir gesehen haben, war lang.", ("den", "der", "das"),
            "The film we saw was long."),
           ("Er fährt ein Auto, ___ sehr alt ist.", ("das", "den", "der"),
            "He drives a car that is very old."),
           ("Hier wohnen Leute, ___ gern feiern.", ("die", "der", "das"),
            "People who like to party live here.")]
    build = [("Hier ist das Buch, das ___ ___ ___.", ("ich", "gerade", "lese"),
              "Here's the book I'm reading at the moment.", 7),
             ("Wo ist der Laden, der ___ ___ ___?", ("auch", "Fahrräder", "verleiht"),
              "Where's the shop that hires out bicycles too?", 7),
             ("Ich mag die Jacke, die ___ ___ ___.", ("du", "heute", "trägst"),
              "I like the jacket you're wearing today.", 7)]
    choice = [(("Wo ist der Schlüssel, den ich gesucht habe?",
                "Wo ist der Schlüssel, den ich habe gesucht?",
                "Wo ist der Schlüssel, habe den ich gesucht?"),
               "Where's the key I was looking for?", 7, "habe"),
              (("Ich brauche ein Zelt, das nicht viel kostet.",
                "Ich brauche ein Zelt, das nicht kostet viel.",
                "Ich brauche ein Zelt, kostet das nicht viel."),
               "I need a tent that doesn't cost much.", 7, "kostet")]
    change = {"prompt": "Mach einen Satz daraus: Was geht ans Ende?",
              "prompt_en": "Make it one sentence: what goes to the end?",
              "from": _words("Ich suche den Schlüssel. Ich habe ihn verloren.",
                             "a b c d e f g h"),
              "to": _words("Ich suche den Schlüssel, den ich verloren habe.",
                           "a b c d g e h f"),
              "tap": "f", "en": "I'm looking for the key I've lost.", "show": _end(7, "habe")}
    full = [("gap", {"sentence": s, "options": list(o), "en": en}) for s, o, en in gap]
    for sentence, tiles, en, at in build:
        full.append(("build", {"sentence": sentence, "tiles": list(tiles), "en": en,
                               "show": _end(at, tiles[-1])}))
    for options, en, at, word in choice:
        full.append(("choice", {"prompt": "Was ist richtig?", "options": list(options),
                                "en": en, "show": _end(at, word)}))
    full.append(("grammar.change", change))
    full += [(t, _example(f"types/{t}/v1/examples/valid/b1_relative")["data"])
             for t in ("grammar.change", "grammar.sort", "grammar.endings")]
    return tuple({"id": f"probe.{RULE}.{n}", "type": type_, "v": 1, "rev": 1, "data": data,
                  "level": "B1", "pattern_key": RULE, "tags": ["practice"]}
                 for n, (type_, data) in enumerate(full, start=1))


@cache
def live_unit() -> LiveTopic:
    return unit().live()


@cache
def live_card() -> LiveCard:
    built = build_card(card().fields | {"rev": 1}, [
        {"id": p.id, "type": p.type, "v": p.v, "rev": 1, "data": p.data, "role": p.role}
        for p in card().pieces], practice())
    assert built is not None
    return built


def step() -> Step:
    return step_of(STEP)


def path_to_a2() -> tuple[Step, ...]:
    """The repo's path as far as it goes without a unit of B1."""
    return tuple(s for s in repo_path() if s.level.value <= "A2")


def real_rules() -> set[str]:
    """The rules that the real units of B1 have brought."""
    return {s.pattern for s in repo_path()} - {s.pattern for s in path_to_a2()}


def take_out_the_real(content: Path) -> None:
    """Takes the real units of B1 and their rules out of a copy of content/."""
    units = {raw["id"] for file in (content / "topics").glob("[!_]*.json")
             if (raw := json.loads(file.read_text(encoding="utf-8"))).get("course")
             and raw["level"] > "A2"}
    path = json.loads((content / "path.json").read_text(encoding="utf-8"))
    path["steps"] = [s for s in path["steps"] if s["level"] <= "A2"]
    path["phrases"] = [p for p in path["phrases"] if p["unit"] not in units]
    (content / "path.json").write_text(json.dumps(path), encoding="utf-8")
    for folder, gone in (("topics", units), ("grammar", real_rules())):
        order = content / folder / "_order.json"
        names = json.loads(order.read_text(encoding="utf-8"))
        order.write_text(json.dumps([n for n in names if n not in gone]), encoding="utf-8")
        for name in gone:
            (content / folder / f"{name}.json").unlink()
    for rule in real_rules():
        (content / "practice" / f"{rule}.jsonl").unlink(missing_ok=True)


def as_draft(content: Path) -> None:
    """Puts it into the folder of what waits for approval, as a unit is written there."""
    folder = content / "drafts"
    lines = [json.dumps({"external_id": f"probe-{n}", "licence": "own-work", "origin": "authored"}
                        | {k: v for k, v in p.items() if k not in ("id", "rev")},
                        ensure_ascii=False) for n, p in enumerate(practice())]
    for path, text in {f"topics/{UNIT}.json": json.dumps(unit_file(), ensure_ascii=False),
                       f"grammar/{RULE}.json": json.dumps(card_file(), ensure_ascii=False),
                       f"practice/{RULE}.jsonl": "\n".join(lines) + "\n",
                       "path.json": json.dumps({"steps": [STEP], "phrases": [PHRASE]})}.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text, encoding="utf-8")


def with_b1(topics, cards, monkeypatch) -> None:
    """Puts it, live, beside the repo's own content in a test's in-memory repositories."""
    from app.grammar import path

    before = topics.content

    async def content():
        return [live_unit() if t.id == UNIT else t for t in await before()]

    topics.authored[:] = [t for t in topics.authored
                          if t.course is None or t.level.value <= "A2"] + [live_unit().topic]
    monkeypatch.setattr(topics, "content", content)
    cards.live[:] = [c for c in cards.live if c.card.key not in real_rules()] + [live_card()]
    steps = (*path_to_a2(), step())
    monkeypatch.setattr(path, "repo_path", lambda: steps)


def for_the_app() -> str:
    """What an app that knows the course gets of it, and nothing else: the unit, the card,
    its step and what the unit's exercises test."""
    from app.content import topics as content
    from app.learners.schemas import CefrLevel

    can = frozenset(t.key for t in catalog().types() if catalog().status(*t.key) != "retired")
    more = frozenset({CefrLevel.B1})
    path = path_of([live_unit()], {RULE}, [step()], more)
    return json.dumps({
        "topics": content.served_for([live_unit()], can, 3, more)["topics"],
        "cards": served_for([live_card()], can, 2, more)["cards"],
        "steps": [s | {"needs": STEP["needs"]} for s in path["steps"]],
        "exercises": path["exercises"]}, ensure_ascii=False, indent=1) + "\n"


if __name__ == "__main__":
    out = Path(sys.argv[1]) / FIXTURE
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(for_the_app(), encoding="utf-8")
    print(f"wrote {out}")
