"""Rules to play with (2026-12-21): the set `grammar.v2`: each card's scene,
what its rule does in each exercise (`show`), and what there is to practise
under it. And that the set `grammar`, which the apps from before get, shows
none of it."""

import json

import pytest

from app.grammar.cards import (
    LEVELS,
    PRACTICE_TYPES,
    GrammarCache,
    InMemoryGrammar,
    build_card,
    content_of,
    get_grammar_cache,
    get_grammar_repo,
    served_for,
)
from app.pieces import tools
from app.pieces.catalog import catalog
from app.pieces.content import repo_cards
from tests.conftest import APP_REPO, bearer

ALL = frozenset(t.key for t in catalog().types())
# What the app of 2026-12-18 draws: before scenes and the new exercises.
BEFORE = frozenset(k for k in ALL if k[0] not in (
    "grammar.scene", "grammar.sort", "grammar.endings", "grammar.change", "grammar.place"))
# What the app of 2026-12-23 draws: all but Wohin oder wo?
WITHOUT_PLACE = ALL - {("grammar.place", 1)}
KEY = "word_order.verb_second"


def header(can) -> str:
    return ",".join(f"{t}@{v}" for t, v in sorted(can))


def example(type_: str, name: str) -> dict:
    return next(e.data for e in catalog().get(type_).examples("valid") if e.name == name)


def practice_row(n: int, type_: str, data: dict, level: str, **more) -> dict:
    return {"id": f"i.test.{type_}.{n}", "type": type_, "v": 1, "rev": 1, "data": data,
            "level": level, "card": KEY, **more}


@pytest.fixture
def card():
    """A card of the repo, with a scene of its own, a `show` on its
    first exercise only, and four exercises to practise."""
    repo = next(c for c in repo_cards() if c.pattern_key == KEY)
    pieces = [{"id": "test.scene", "type": "grammar.scene", "v": 1, "rev": 3, "role": "scene",
               "data": example("grammar.scene", "a1_verb_second")}]
    pieces += [{"id": p.id, "type": p.type, "v": p.v, "rev": 1, "role": p.role,
                "data": {k: v for k, v in p.data.items() if k != "show"}}
               for p in repo.pieces if p.role != "scene"]
    first = next(p for p in pieces if p["role"] == "exercise")
    first["data"] = first["data"] | {"show": {
        "sign": "place", "words": [{"at": 1, "word": "fahre", "tag": "2"}],
        "de": "Das Verb steht auf Position 2.", "en": "The verb stands in second place."}}
    practice = [
        practice_row(4, "grammar.change", example("grammar.change", "a1_front"), "A1"),
        practice_row(1, "gap", example("gap", "a1_show_link"), "A2",
                     licence="CC-BY-2.0-FR", attribution="Tatoeba (tatoeba.org): CK"),
        practice_row(2, "gap", example("gap", "a1_show_link"), "A0"),
        # Nothing a card practises with, and no level: never offered.
        practice_row(3, "match", {"pairs": []}, "A1"),
        practice_row(5, "gap", example("gap", "a1_show_link"), None),
    ]
    return build_card(repo.fields | {"rev": 7}, pieces, practice)


def test_the_second_set_has_the_scene_the_signs_and_the_practice(card):
    body, = served_for([card], ALL, 2)["cards"]
    assert body["scene"]["id"] == "test.scene" and body["scene"]["rev"] == 3
    assert body["scene"]["type"] == "grammar.scene" and len(body["scene"]["frames"]) == 2
    assert body["exercises"][0]["show"]["sign"] == "place"
    assert all("show" not in e for e in body["exercises"][1:])
    # By level, the easiest first; only what a card practises with.
    assert [(p["level"], p["id"]) for p in body["practice"]] == [
        ("A0", "i.test.gap.2"), ("A1", "i.test.grammar.change.4"), ("A2", "i.test.gap.1")]
    last = body["practice"][-1]
    assert last["sentence"] and last["show"]["de"] == "mit + Dativ"
    assert last["source"] == {"attribution": "Tatoeba (tatoeba.org): CK",
                              "licence": "CC-BY-2.0-FR"}
    assert "source" not in body["practice"][0]


def test_an_app_gets_only_what_it_draws(card):
    can = ALL - {("grammar.scene", 1), ("grammar.change", 1)}
    body, = served_for([card], can, 2)["cards"]
    assert "scene" not in body
    assert {p["type"] for p in body["practice"]} == {"gap"}
    # A card needs its own examples and exercises, scene or not.
    assert served_for([card], ALL - {("choice", 1)}, 2)["cards"] == []


def test_an_app_without_wohin_oder_wo_gets_the_card_as_before(card):
    """The type came on 2026-12-23: an app from before gets every card, and
    under it what it always got."""
    place = practice_row(6, "grammar.place", example("grammar.place", "a2_mouse_under_table"),
                         "A2", card=card.card.key)
    repo = next(c for c in repo_cards() if c.pattern_key == KEY)
    rows = [{"id": p.ref.id, "type": p.ref.type, "v": p.ref.v, "rev": p.ref.rev,
             "data": dict(p.data), "level": p.level, "card": KEY} for p in card.practice]
    pieces = [{"id": p.id, "type": p.type, "v": p.v, "rev": 1, "role": p.role, "data": p.data}
              for p in repo.pieces]
    before = build_card(repo.fields | {"rev": 7}, pieces, rows)
    now = build_card(repo.fields | {"rev": 7}, pieces, [*rows, place])
    assert [p.ref.type for p in now.practice].count("grammar.place") == 1
    # The same bytes, and so the same version: it doesn't even fetch them again.
    assert served_for([now], WITHOUT_PLACE, 2) == served_for([before], WITHOUT_PLACE, 2)
    assert served_for([now], BEFORE) == served_for([before], BEFORE)
    # An app that draws it gets it under its card, with both its sentences.
    body, = served_for([now], ALL, 2)["cards"]
    got, = [p for p in body["practice"] if p["type"] == "grammar.place"]
    assert got["level"] == "A2" and got["v"] == 1 and got["id"] == "i.test.grammar.place.6"
    assert got["into"]["show"]["words"][-1]["word"] == "de[n]"
    assert got["inside"]["de"] == "Die Maus läuft unter dem Tisch."


def test_the_first_set_shows_none_of_it(card):
    for can in (ALL, BEFORE):
        body, = served_for([card], can)["cards"]
        assert not {"scene", "practice"} & set(body)
        assert "show" not in json.dumps(body)
    assert "show" not in content_of([card.card]).model_dump_json()
    # Not even by its version: an app from before doesn't fetch it again.
    plain = build_card({"pattern_key": KEY, "rule_de": card.card.rule_de,
                        "rule_en": card.card.rule_en, "rev": 7},
                       [{"id": p.id, "type": p.type, "v": 1, "rev": 1, "role": p.role,
                         "data": {k: v for k, v in p.data.items() if k != "show"}}
                        for p in next(c for c in repo_cards() if c.pattern_key == KEY).pieces
                        if p.role != "scene"])
    assert served_for([plain], BEFORE)["version"] == served_for([card], BEFORE)["version"]
    assert content_of([plain.card]).version == content_of([card.card]).version


def test_what_a_card_practises_with_is_what_the_catalog_says():
    meta = catalog().versions["grammar_card", 1].meta
    assert set(meta["pieces"]["practice"]) == PRACTICE_TYPES
    assert tuple(meta["levels"]) == LEVELS
    for type_ in PRACTICE_TYPES:
        assert catalog().get(type_).meta["binding"] == "free"


@pytest.fixture
def client2(client, card):
    """The app over a repository with that one card."""
    from app.main import app

    repo, cache = InMemoryGrammar([card]), GrammarCache()
    app.dependency_overrides[get_grammar_repo] = lambda: repo
    app.dependency_overrides[get_grammar_cache] = lambda: cache
    yield client
    app.dependency_overrides.pop(get_grammar_repo, None)
    app.dependency_overrides.pop(get_grammar_cache, None)


def test_the_route_and_the_manifest(client2):
    say = bearer() | {"X-Pieces": header(ALL)}
    r = client2.get("/v1/content/grammar?v=2", headers=say)
    assert r.status_code == 200, r.text
    assert r.headers["etag"] == f'"{r.json()["version"]}"' and "X-Pieces" in r.headers["vary"]
    assert len(r.json()["cards"][0]["practice"]) == 3
    sets = client2.get("/v1/content/manifest", headers=say).json()["sets"]
    assert sets["grammar.v2"] == r.json()["version"] != sets["grammar"]
    assert client2.get("/v1/content/grammar?v=2", headers=say | {
        "If-None-Match": r.headers["etag"]}).status_code == 304
    # The first set, for the same app.
    first = client2.get("/v1/content/grammar", headers=say).json()
    assert first["version"] == sets["grammar"] and "practice" not in first["cards"][0]
    # An app that doesn't say what it draws never hears of the second one.
    plain = client2.get("/v1/content/manifest", headers=bearer()).json()["sets"]
    assert "grammar.v2" not in plain
    assert "practice" not in client2.get("/v1/content/grammar?v=2",
                                         headers=bearer()).json()["cards"][0]


# ---- The repo's own cards, with the sample delivery -------------------------------------

def test_every_card_of_the_repo_is_served_with_its_scene_and_its_signs():
    body = json.loads(tools.app_grammar_v2(catalog()))
    assert len(body["cards"]) == 42
    for card in body["cards"]:
        frames = card["scene"]["frames"]
        assert 2 <= len(frames) <= 6, card["key"]
        # Every exercise says what its rule does, in both languages.
        assert all(e["show"]["de"] and e["show"]["en"] for e in card["exercises"]), card["key"]
    practice = {p["id"]: (card["key"], p) for card in body["cards"] for p in card["practice"]}
    assert len(practice) == 14
    assert {p["type"] for _, p in practice.values()} == PRACTICE_TYPES
    # What the first set answers is the same cards, without all that.
    first = json.loads(tools.app_grammar_pieces(catalog()))
    stripped = [{k: v for k, v in c.items() if k not in ("scene", "practice")}
                | {"exercises": [{k: v for k, v in e.items() if k != "show"}
                                 for e in c["exercises"]]} for c in body["cards"]]
    assert stripped == first["cards"]


def test_the_apps_fixture_is_that_set():
    path = APP_REPO / "test" / "pieces" / "grammar_v2.json"
    if not path.parent.exists():
        pytest.skip("the app's checkout isn't beside this one")
    assert path.read_text(encoding="utf-8") == tools.app_grammar_v2(catalog())
