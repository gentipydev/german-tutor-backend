"""The catalog's files and the backend's models say the same.

The schema files (catalog/types/*/v1/schema.json) are written by hand, and
the rules in app/pieces/checks.py on plain dicts; the Pydantic models
(app/topics/schemas.py) are what the routes return. Neither is made from
the other, so this holds them together: for a piece's data in its normal
form (the step without its `kind`, no nulls, JSON's own types)

    the model accepts it  ⇔  its schema and its error rules accept it

for every step of today's content, every exercise of today's grammar cards,
every example of the catalog, and some thousand one-mistake variants of the
content (a field dropped, an unknown one added, a text emptied or too long,
a list one shorter, one longer, with an item twice, turned round, an id
misspelt). What only the catalog knows is left out by name: whether a
noun's article is the catalog's (`article_fits`), and which pieces of a
topic may be optional."""

import copy
import json
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from app.brain.catalog import CATALOG
from app.pieces.catalog import catalog
from app.pieces.checks import Context, Piece
from app.topics.content import topics
from app.topics.schemas import Step, TopicContent
from app.pieces.content import course_content, repo_cards, step_content

STEP = TypeAdapter(Step)
PATTERNS = {key: (p.min_level.value if p.min_level else None) for key, p in CATALOG.items()}
CTX = Context(patterns=PATTERNS)  # no lexicon: the models have none
# The grammar cards as one document, as they were written before they were
# pieces (app/grammar/content.json until 2026-12-18): kept to hold the files
# and the models together on the same content.
GRAMMAR = json.loads((Path(__file__).parent / "snapshots"
                      / "grammar_content_2026_12_18.json").read_text(encoding="utf-8"))
# Rules of the catalog the models don't have.
BEYOND_THE_MODELS = {"article_fits", "optional_pieces_only_of_the_course"}
# Types the backend has no model for: a grammar card's own parts, served as the
# data the checks let through (app/grammar/cards.py).
WITHOUT_A_MODEL = {"grammar.scene", "grammar.sort", "grammar.endings", "grammar.change",
                   "grammar.place"}
# Examples outside the normal form, where the files are stricter on purpose:
# `kind` is the piece's column and never a field of its data (the models
# read it as their discriminator), and JSON's own types are taken as they
# are (the models would read "yes" as true).
OUTSIDE_THE_NORMAL_FORM = {"gap@1/kind_inside", "match@1/pictures_as_text"}


def model_accepts(kind: str, data) -> bool:
    """Whether the backend's model takes it: a step's, or for a grammar
    card's example the card's own `Example` model."""
    try:
        if kind == "grammar.example":
            from app.grammar.cards import Example

            Example.model_validate(data)
        else:
            STEP.validate_python({"kind": kind, **data} if isinstance(data, dict) else data)
        return True
    except ValidationError:
        return False


# Rules a piece is held to by itself, which the models hold a whole topic to
# (the topic tests below compare those).
THE_TOPICS_IN_THE_MODELS = {"word_ids_once", "line_ids_once"}


def files_accept(kind: str, data) -> bool:
    return not catalog().check_piece(kind, 1, data, CTX).rules() - THE_TOPICS_IN_THE_MODELS


def every_piece() -> list[tuple[str, str, dict]]:
    """(where, type, data) for every step of every topic and every exercise
    of every grammar card."""
    out = [(f"{t.id}[{n}]", s.kind, step_content(s))
           for t in topics() for n, s in enumerate(t.steps)]
    out += [(f"{card['key']}[{n}]", e["kind"], {k: v for k, v in e.items() if k != "kind"})
            for card in GRAMMAR["cards"] for n, e in enumerate(card["exercises"])]
    return out


def every_example() -> list[tuple[str, str, dict]]:
    """(where, type, data) for every example of every grammar card."""
    return [(f"{card['key']} example {n}", "grammar.example", dict(e))
            for card in GRAMMAR["cards"] for n, e in enumerate(card["examples"])]


def test_every_step_of_todays_content_is_valid_in_both():
    pieces = every_piece()
    assert len(pieces) == 561 + 104
    for where, kind, data in pieces:
        report = catalog().check_piece(kind, 1, data, CTX)
        assert report.ok, f"{where} ({kind}): {report.as_dict()}"
        assert model_accepts(kind, data), where


# ---- One mistake at a time ------------------------------------------------------------

def _paths(node, path=()):
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _paths(value, (*path, key))
    elif isinstance(node, list):
        for n, value in enumerate(node):
            yield from _paths(value, (*path, n))


def _at(node, path):
    for part in path:
        node = node[part]
    return node


def mistakes(data: dict):
    """One-mistake variants of `data`: (what, the variant)."""
    for path, node in list(_paths(data)):
        def variant(change, _path=path):
            out = copy.deepcopy(data)
            if _path:
                change(_at(out, _path[:-1]), _path[-1])
            else:
                change({"": out}, "")
            return out
        name = ".".join(map(str, path)) or "/"
        if path:
            if isinstance(path[-1], str):
                yield f"{name} dropped", variant(lambda parent, key: parent.pop(key))
        if isinstance(node, dict):
            yield f"{name} + unknown field", variant(
                lambda parent, key: (parent[key] if key != "" else parent[""]).update(zz="x"))
        elif isinstance(node, str) and path:
            yield f"{name} emptied", variant(lambda parent, key: parent.__setitem__(key, ""))
            yield f"{name} too long", variant(
                lambda parent, key: parent.__setitem__(key, "x" * 2601))
            yield f"{name} misspelt", variant(
                lambda parent, key: parent.__setitem__(key, "Kein Id!"))
            yield f"{name} with a gap more", variant(
                lambda parent, key: parent.__setitem__(key, parent[key] + " ___"))
            yield f"{name} without gaps", variant(
                lambda parent, key: parent.__setitem__(key, parent[key].replace("___", "x")))
        elif isinstance(node, list) and path and node:
            yield f"{name} one shorter", variant(lambda parent, key: parent[key].pop())
            yield f"{name} first item twice", variant(
                lambda parent, key: parent[key].__setitem__(-1, copy.deepcopy(parent[key][0])))
            yield f"{name} one longer", variant(
                lambda parent, key: parent[key].append(copy.deepcopy(parent[key][0])))
            yield f"{name} turned round", variant(lambda parent, key: parent[key].reverse())
        elif isinstance(node, bool) and path:
            yield f"{name} flipped", variant(
                lambda parent, key: parent.__setitem__(key, not parent[key]))


def test_every_grammar_example_of_today_is_valid_in_both():
    examples = every_example()
    assert len(examples) == 52
    for where, kind, data in examples:
        report = catalog().check_piece(kind, 1, data, CTX)
        assert report.ok, f"{where}: {report.as_dict()}"
        assert model_accepts(kind, data), where


def test_one_mistake_at_a_time_both_say_the_same():
    tried = refused = 0
    apart = []
    for where, kind, data in every_piece() + every_example():
        for what, variant in mistakes(data):
            tried += 1
            model, files = model_accepts(kind, variant), files_accept(kind, variant)
            refused += not files
            if model != files:
                apart.append(
                    f"{where} ({kind}), {what}: the model {'accepts' if model else 'refuses'}, "
                    f"the files {'accept' if files else 'refuse'}: "
                    f"{catalog().check_piece(kind, 1, variant, CTX).as_dict()}")
    assert not apart, f"{len(apart)} apart, the first: " + "\n".join(apart[:6])
    assert tried > 5000 and refused > tried / 3


# ---- The catalog's examples -----------------------------------------------------------

def _examples():
    for t in catalog().types():
        if t.type in WITHOUT_A_MODEL:
            continue
        for kind in ("valid", "invalid"):
            for example in t.examples(kind):
                yield pytest.param(t, example, id=f"{t.name}/{kind}/{example.name}")


@pytest.mark.parametrize("t, example", list(_examples()))
def test_an_example_is_valid_for_the_model_when_it_is_for_the_files(t, example):
    if example.error and example.error.get("rule") in (BEYOND_THE_MODELS
                                                       | THE_TOPICS_IN_THE_MODELS):
        return
    if f"{t.name}/{example.name}" in OUTSIDE_THE_NORMAL_FORM:
        assert model_accepts(t.type, example.data) and not files_accept(t.type, example.data)
        return
    assert model_accepts(t.type, example.data) == files_accept(t.type, example.data)


# ---- Topics ---------------------------------------------------------------------------

def _topic_model_accepts(fields: dict, pieces: list[dict]) -> bool:
    try:
        TopicContent.model_validate(
            fields | {"steps": [{"kind": p["type"], **p["data"]} for p in pieces]})
        return True
    except ValidationError:
        return False


def as_pieces(topic) -> tuple[dict, list[Piece]]:
    fields = topic.model_dump(mode="json", exclude={"steps", "course"})
    if topic.course is not None:
        fields["course"] = course_content(topic)
    return fields, [Piece(type=s.kind, data=step_content(s)) for s in topic.steps]


def test_every_topic_of_today_is_a_valid_composition_without_a_warning():
    """The level's numbers too (tests/test_topics_levels.py holds the content
    to them): not one warning."""
    assert len(topics()) == 56
    for topic in topics():
        fields, pieces = as_pieces(topic)
        report = catalog().check_topic(fields, pieces, Context(
            patterns=PATTERNS, cards=frozenset(c.pattern_key for c in repo_cards())))
        assert report.ok and not report.warnings, f"{topic.id}: {report.as_dict()}"


@pytest.mark.parametrize("kind", ["valid", "invalid"])
def test_a_topic_example_is_valid_for_the_model_when_it_is_for_the_files(kind):
    topic = catalog().versions["topic", 1]
    examples = topic.examples(kind)
    assert examples
    for example in examples:
        if example.error and example.error.get("rule") in BEYOND_THE_MODELS:
            continue
        pieces = [Piece(type=p["type"], data=p["data"], optional=p.get("optional", False))
                  for p in example.pieces]
        files = catalog().check_topic(example.data, pieces, CTX).ok
        assert _topic_model_accepts(example.data, example.pieces) == files, example.name


def test_one_mistake_in_a_topics_composition_both_say_the_same():
    """Pieces dropped, doubled and moved, for every topic: the format's
    order, the ids and what the listening exercises point at."""
    tried = 0
    for topic in topics():
        fields, pieces = as_pieces(topic)
        raw = [{"type": p.type, "data": p.data} for p in pieces]
        variants = []
        for n in range(len(raw)):
            variants.append((f"without piece {n}", raw[:n] + raw[n + 1:]))
            variants.append((f"piece {n} twice", raw[:n + 1] + raw[n:]))
            variants.append((f"piece {n} last", raw[:n] + raw[n + 1:] + [raw[n]]))
            variants.append((f"piece {n} first", [raw[n]] + raw[:n] + raw[n + 1:]))
        for what, variant in variants:
            tried += 1
            files = catalog().check_topic(
                fields, [Piece(type=p["type"], data=p["data"]) for p in variant], CTX)
            assert _topic_model_accepts(fields, variant) == files.ok, (
                f"{topic.id}, {what}: {files.as_dict()}")
        for what, variant in mistakes(fields):
            if what == "format dropped" and topic.format == "prepare":
                # Without `format` the model takes a training; the catalog
                # takes the pieces' format, as the database (which has no
                # such column) does.
                assert catalog().check_topic(variant, pieces, CTX).ok
                continue
            tried += 1
            files = catalog().check_topic(variant, pieces, CTX)
            assert _topic_model_accepts(variant, raw) == files.ok, (
                f"{topic.id}, {what}: {files.as_dict()}")
    assert tried > 3000


# ---- Grammar cards ----------------------------------------------------------------------

def test_every_grammar_card_of_today_is_a_valid_composition():
    from app.grammar.cards import GrammarFile
    from app.pieces.content import repo_cards

    cards = repo_cards()
    assert len(cards) == 42
    # A scene, two examples and four exercises each.
    assert sum(len(c.pieces) for c in cards) == 42 + 84 + 168
    GrammarFile.model_validate(GRAMMAR)  # the old file, by its own model
    for card in cards:
        pieces = [Piece(type=p.type, data=p.data, id=p.id, role=p.role) for p in card.pieces]
        report = catalog().check_card(card.fields, pieces, CTX)
        assert report.ok and not report.warnings, f"{card.pattern_key}: {report.as_dict()}"


@pytest.mark.parametrize("kind", ["valid", "invalid"])
def test_a_card_example_is_valid_for_the_model_when_it_is_for_the_files(kind):
    """The model of a served card: two examples, three or four exercises of
    the three kinds, a pattern of the catalog that counts. (A scene has no
    model: its data is served as the checks let it through, one at most and
    first.)"""
    from app.grammar.cards import GrammarCard, GrammarFile, cards_of

    def model(fields: dict, pieces: list[dict]) -> bool:
        try:
            exercises = [p for p in pieces if p.get("role") == "exercise"]
            roles = [p.get("role") for p in pieces]
            if sorted(roles, key=["scene", "example", "exercise"].index) != roles or (
                    roles.count("scene") > 1):
                return False  # the file's two lists can't say "an exercise first"
            raw = GrammarFile.model_validate({"cards": [{
                "key": fields.get("pattern_key"), "rule_de": fields.get("rule_de"),
                "rule_en": fields.get("rule_en"),
                "examples": [p["data"] for p in pieces if p.get("role") == "example"],
                "exercises": [{"kind": p["type"], **p["data"]} for p in exercises]}]})
            card, = cards_of(raw)
            return card.level.value in ("A0", "A1", "A2", "B1") and isinstance(card, GrammarCard)
        except (ValidationError, ValueError):
            return False

    card = catalog().versions["grammar_card", 1]
    examples = card.examples(kind)
    assert examples
    for example in examples:
        pieces = [Piece(type=p["type"], data=p["data"], role=p.get("role"))
                  for p in example.pieces]
        files = catalog().check_card(example.data, pieces, CTX).ok
        assert model(example.data, example.pieces) == files == (kind == "valid"), example.name
