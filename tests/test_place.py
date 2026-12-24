"""Wohin oder wo? (`grammar.place`, 2026-12-23): where its two sentences differ,
and that the catalog's sentence about the parts of a place is the checks' table
(the app holds its own table to the same sentence)."""

import re

import pytest

from app.pieces import checks
from app.pieces.catalog import catalog
from app.pieces.checks import PLACE_PARTS, PLACE_PLACES, PLACE_THINGS, place_case

TYPE = catalog().get("grammar.place")


def piece(into: str, inside: str, **more) -> dict:
    return {"thing": "mouse", "place": "table", "relation": "unter",
            "into": {"de": into, "en": "a", "show": {"sign": "light", "words": [], "de": "x",
                                                     "en": "x"}},
            "inside": {"de": inside, "en": "b", "show": {"sign": "light", "words": [], "de": "x",
                                                         "en": "x"}},
            "ask": "picture", "answer": "into"} | more


@pytest.mark.parametrize("into, inside, found", [
    # The article alone: the fifth word of both.
    ("Die Maus läuft unter den Tisch.", "Die Maus läuft unter dem Tisch.", (4, 4, 4)),
    # Two words and one: "im" is "in dem", and it is the fourth word.
    ("Das Kind läuft in den Garten.", "Das Kind läuft im Garten.", (4, 4, 3)),
    # One word each.
    ("Das Kind läuft ins Haus.", "Das Kind läuft im Haus.", (4, 3, 3)),
    # More than one place, or none.
    ("Die Maus läuft unter den Tisch.", "Die Maus sitzt unter dem Tisch.", None),
    ("Die Maus läuft unter den Tisch.", "Die Maus läuft unter den Tisch.", None),
    ("Die Maus läuft unter den Tisch.", "Sie ist dort.", None),
])
def test_the_one_place_in_which_they_differ(into, inside, found):
    assert place_case(piece(into, inside)) == found


def test_the_drawings_are_the_schemas_and_every_place_has_a_part():
    properties = TYPE.schema["properties"]
    assert set(PLACE_THINGS) == set(properties["thing"]["enum"])
    assert set(PLACE_PLACES) == set(properties["place"]["enum"]) == set(PLACE_PARTS)
    every = set(properties["relation"]["enum"])
    assert all(parts and parts <= every for parts in PLACE_PARTS.values())
    assert set().union(*PLACE_PARTS.values()) == every
    # A place's article in both cases, for each of them.
    assert set(checks._PLACE_CASES) == set(PLACE_PLACES.values())


def test_the_catalog_says_which_place_has_which_part():
    """The rule's own sentence: "table auf, unter, über; garden in, über; …"."""
    text = next(r["text"] for r in TYPE.meta["rules"] if r["name"] == "the_place_has_that_part")
    said = {place: set(re.split(r",\s*", parts)) for place, parts in
            re.findall(r"(\w+) ((?:\w+(?:, )?)+)[;.]", text.split(": ", 1)[1])}
    assert said == PLACE_PARTS


@pytest.mark.parametrize("place, relation", [
    (place, relation) for place, parts in sorted(PLACE_PARTS.items())
    for relation in sorted(parts)])
def test_a_piece_of_every_picture_is_taken(place, relation):
    """Each of the twelve pictures, with the sentences that go with it."""
    noun = PLACE_PLACES[place]
    accusative, dative = checks._PLACE_CASES[noun]
    lit = {"den": "de[n]", "dem": "de[m]", "die": "d[ie]", "der": "d[er]", "das": "d[as]"}

    def sentence(article: str, case: str, en: str) -> dict:
        return {"de": f"Die Maus läuft {relation} {article} {noun}.", "en": en,
                "show": {"sign": "link",
                         "words": [{"at": 3, "word": relation}, {"at": 4, "word": lit[article]}],
                         "de": f"{case}: {article} {noun}", "en": f"{case}: {article} {noun}"}}

    data = {"thing": "mouse", "place": place, "relation": relation,
            "into": sentence(accusative, "Wohin? Akkusativ", "It runs there."),
            "inside": sentence(dative, "Wo? Dativ", "It is running around there."),
            "ask": "picture", "answer": "into"}
    report = catalog().check_piece("grammar.place", 1, data, checks.Context())
    assert [f"{i.rule} {i.path}: {i.message}" for i in report.errors] == []
    # The same piece with a part the place hasn't is refused for that alone.
    other = sorted(set().union(*PLACE_PARTS.values()) - PLACE_PARTS[place])
    for wrong in other:
        bad = data | {"relation": wrong}
        for key in ("into", "inside"):
            s = bad[key]
            bad = bad | {key: s | {"de": s["de"].replace(f" {relation} ", f" {wrong} "),
                                   "show": s["show"] | {"words": [
                                       {"at": 3, "word": wrong}, s["show"]["words"][1]]}}}
        refused = catalog().check_piece("grammar.place", 1, bad, checks.Context())
        assert [i.rule for i in refused.errors] == ["the_place_has_that_part"], (place, wrong)
