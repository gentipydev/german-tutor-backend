"""The catalog (catalog/): the contract between the database, the backend,
the app, the import and the content pipeline. Its examples are its
conformance suite: every valid one is accepted, every invalid one refused
for the reason it gives. And what the catalog says about a type is what the
backend does with it (stations, counted questions, the levels' numbers)."""

import ast
import json
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from app.pieces import checks, lint
from app.pieces.catalog import FORMAT, ROOT, catalog, files_hash
from app.topics import schemas
from app.topics.content import topics
from app.pieces.content import step_content
from app.topics.spec import LEVEL_SPEC, UNIT_SPEC
from app.topics.stations import STATION_OF

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pieces_catalog  # noqa: E402

CTX = pieces_catalog.context()
KINDS = sorted(STATION_OF)
FULL = {"words", "dialogue", "gap", "build", "article", "match", "listen", "hear_pick",
        "hear_build", "hear_word", "grammar", "choice"}
CARRIED = {"reading", "expressions", "argue"}


def test_the_catalog_is_right():
    assert lint.problems(catalog(), CTX) == {}


# Types that are not a step of a topic: a grammar card's own parts.
BEYOND_STEPS = {"grammar.example", "grammar.scene", "grammar.sort", "grammar.endings",
                "grammar.change", "grammar.place"}


def test_todays_fifteen_kinds_are_version_1_of_fifteen_types():
    assert sorted(t.type for t in catalog().types() if t.type not in BEYOND_STEPS) == KINDS
    assert {t.type for t in catalog().types()} == set(KINDS) | BEYOND_STEPS
    assert all(t.v == 1 for t in catalog().types())
    assert {t.type for t in catalog().types() if t.meta["depth"] == "full"} == (
        FULL | BEYOND_STEPS)
    assert {t.type for t in catalog().types() if t.meta["depth"] == "carried"} == CARRIED


def test_the_index_names_every_version_and_the_hash_of_the_files():
    index = catalog().index
    assert index["format"] == FORMAT
    assert index["hash"] == files_hash(ROOT) == catalog().hash
    assert index["lexicon_hash"] == files_hash(ROOT, lexicon=True) != index["hash"]
    assert [(r["type"], r["v"], r["status"]) for r in index["types"]] == [
        (kind, 1, "active") for kind in sorted(set(KINDS) | BEYOND_STEPS)]
    assert sorted((r["type"], r["v"]) for r in index["compositions"]) == [
        ("grammar_card", 1), ("topic", 1)]
    for row in index["types"]:
        assert row["schema_hash"] == catalog().get(row["type"], row["v"]).schema_hash


def _examples(kind):
    return [pytest.param(t, example, id=f"{t.name}/{example.name}")
            for t in catalog().versions.values() for example in t.examples(kind)]


@pytest.mark.parametrize("t, example", _examples("valid"))
def test_a_valid_example_is_accepted(t, example):
    report = lint.example_report(catalog(), t, example, CTX)
    assert report.ok, report.as_dict()


@pytest.mark.parametrize("t, example", _examples("invalid"))
def test_an_invalid_example_is_refused_for_its_reason(t, example):
    report = lint.example_report(catalog(), t, example, CTX)
    assert not report.ok
    assert lint.refused_as_said(report, example.error), report.as_dict()
    # In plain words, and saying where.
    assert all(issue.message and issue.rule for issue in report.errors)


def test_a_types_station_is_the_backends():
    assert {t.type: t.meta["station"] for t in catalog().types()
            if t.type not in BEYOND_STEPS} == STATION_OF
    # A card's own parts belong to the station their card does.
    for name in BEYOND_STEPS:
        assert catalog().get(name).meta["station"] == STATION_OF["grammar"]


def test_bound_types_are_those_with_recorded_items_or_pointers():
    bound = {t.type for t in catalog().types() if t.meta["binding"] == "bound"}
    assert bound == {"words", "dialogue", "listen", "hear_pick", "hear_build", "hear_word"}
    for t in catalog().types():
        items = t.meta["items"]
        if items and items.get("clip"):
            assert t.meta["binding"] == "bound"
        if any(p.get("to") in ("line", "word", "dialogue") for p in t.meta["points_at"]):
            assert t.meta["binding"] == "bound"


def _counted(count: str, data: dict) -> int:
    return {"none": 0, "one": 1, "five": 5,
            "each_pair": len(data.get("pairs", ())),
            "each_question": len(data.get("questions", ())),
            "each_choice": sum("choices" in line for line in data.get("lines", ())),
            }[count]


def test_a_types_questions_are_counted_as_the_backend_counts_them():
    for topic in topics():
        for step in topic.steps:
            meta = catalog().get(step.kind).meta
            counted = _counted(meta["questions"]["count"], step_content(step))
            assert counted == schemas.questions_in(step), (topic.id, step.kind)
            assert meta["scored"] == (counted > 0)


@pytest.mark.parametrize("name, backends", [("level_spec", LEVEL_SPEC),
                                            ("unit_spec", UNIT_SPEC)])
def test_the_levels_numbers_are_the_backends(name, backends):
    spec = catalog().versions["topic", 1].meta[name]
    assert list(spec) == [level.value for level in backends]
    for level, numbers in backends.items():
        mine = {k: (sorted(v) if isinstance(v, frozenset) else list(v) if isinstance(v, tuple)
                    else v)
                for k, v in asdict(numbers).items()
                if k != "level" and v is not None and v != frozenset()}
        assert spec[level.value] == mine, level


def test_the_exercise_groups_are_the_backends():
    assert checks.TRAINING_EXERCISES == schemas.TRAINING_EXERCISES
    assert checks.PREPARE_EXERCISES == schemas.PREPARE_EXERCISES
    assert checks.LISTENING_EXERCISES == schemas.LISTENING_EXERCISES
    assert checks.SLOT == schemas.SLOT
    optional = set(catalog().versions["topic", 1].meta["pieces"]["optional"])
    assert optional == schemas.COURSE_KINDS


def test_the_checks_are_pure():
    """app/pieces/checks.py is a library for the content pipeline too: the
    standard library and jsonschema, nothing of the backend, no files, no
    database."""
    tree = ast.parse(Path(checks.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= {"re", "collections", "dataclasses", "typing", "jsonschema"}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not names & {"open", "Path", "print", "input"}


def test_a_report_says_it_in_plain_words_with_the_place():
    report = catalog().check_piece("gap", 1, {
        "sentence": "Ich bin Tom.", "options": ["heiße", "heißt", "heißen"]}, CTX)
    assert report.as_dict() == {"ok": False, "warnings": [], "errors": [{
        "rule": "one_gap", "path": "sentence",
        "message": "The sentence has exactly one gap (___). (it has 0)"}]}
    wrong = catalog().check_piece("gap", 1, {"sentence": "Ich ___ Tom.", "options": ["a"]},
                                  CTX)
    assert [(i.rule, i.path) for i in wrong.errors] == [("schema", "options")]


def test_a_warning_reports_and_doesnt_block():
    report = catalog().check_piece("gap", 1, {
        "sentence": "Ich heiße ___ und du heißt Tom.", "options": ["Tom", "Lena", "Max"]},
        CTX)
    assert report.ok and [i.rule for i in report.warnings] == ["answer_not_given_away"]
    spaced = catalog().check_piece("article", 1, {"noun": "Name ", "article": "der",
                                                  "en": "the name"})
    assert spaced.ok and [i.rule for i in spaced.warnings] == ["no_space_around"]


def test_a_noun_the_catalog_hasnt_met_is_a_warning_a_wrong_article_an_error():
    new = catalog().check_piece("article", 1, {"noun": "Quastenflosser",
                                               "article": "der", "en": "the coelacanth"}, CTX)
    assert new.ok and [i.rule for i in new.warnings] == ["article_known"]
    wrong = catalog().check_piece("article", 1, {"noun": "Name", "article": "das",
                                                 "en": "the name"}, CTX)
    assert wrong.rules() == {"article_fits"}


def test_spelling_only_warns_and_only_about_german():
    ctx = checks.Context(spelling=frozenset({"ich", "heiße", "tom", "heißt", "heißen"}))
    report = catalog().check_piece("gap", 1, {
        "sentence": "Ich ___ Tomm.", "options": ["heiße", "heißt", "heißen"],
        "en": "My nmae is Tom."}, ctx)
    assert report.ok
    assert [(i.rule, i.path, i.message) for i in report.warnings] == [
        ("spelling", "sentence", "Words the German word list doesn't know. (Tomm)")]


def test_spelling_leaves_endings_and_quoted_words_in_a_reason():
    ctx = checks.Context(spelling=frozenset({"wird", "vorne", "ich", "heißt", "werden", "tom"}))

    def said(reason: str) -> list[str]:
        data = {"sentence": "Ich ___ Tom.", "options": ["heißt", "a", "b"],
                "show": {"sign": "light", "words": [{"at": 0, "word": "Ich"}],
                         "de": reason, "en": "-"}}
        return [i.message for i in catalog().check_piece("gap", 1, data, ctx).warnings]

    assert said("ge- vorne: -st, -en") == []
    assert said("„become“ heißt werden") == []
    assert said("become heißt werden") == [
        "Words the German word list doesn't know. (become)"]


def test_a_python_dollar_is_no_looser_than_postgres():
    """`$` in Python also matches before a final newline; the database's
    and Dart's don't. The checks agree with them."""
    schema = catalog().get("grammar").schema
    assert checks.structure(schema, {"pattern": "word_order.verb_second"}) == []
    assert checks.structure(schema, {"pattern": "word_order.verb_second\n"}) != []


def test_a_type_the_catalog_doesnt_have_is_refused_by_name():
    report = catalog().check_piece("crossword", 1, {})
    assert report.rules() == {"a_type_of_the_catalog"}
    assert catalog().check_piece("gap", 2, {}).rules() == {"a_type_of_the_catalog"}


def test_every_schema_file_is_plain_json_with_its_id():
    for t in catalog().versions.values():
        raw = json.loads((t.folder / "schema.json").read_text(encoding="utf-8"))
        home = "" if t.composition else "types/"
        assert raw["$id"] == f"https://sprechi.app/catalog/{home}{t.type}/v{t.v}/schema.json"
