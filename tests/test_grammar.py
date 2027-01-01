"""The grammar cards (app/grammar/, the course's phase 4): one per catalog
pattern that counts from A0, A1 or A2, each checked against its catalog entry;
the examples' motions point at words the sentence has; the exercises are
the topics' own kinds; the set is served with its version as ETag and named
in the manifest; the app's test fixture is the same content."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.brain.catalog import CATALOG
from app.grammar.cards import (
    Example,
    GrammarFile,
    cards_of,
    content_of,
    grammar,
    repo_live_cards,
    version_of,
    words_of,
)
from app.learners.schemas import CefrLevel
from app.topics.content import topics
from tests.conftest import APP_REPO, bearer

APP_FIXTURE = APP_REPO / "test" / "grammar" / "grammar.json"


LEVELS = (CefrLevel.A0, CefrLevel.A1, CefrLevel.A2)


def test_a_card_for_every_pattern_up_to_a2_and_no_other():
    keys = [c.key for c in grammar().cards]
    wanted = [k for k, p in CATALOG.items() if p.min_level in LEVELS]
    assert sorted(keys) == sorted(wanted)
    assert len(keys) == len(set(keys)) == 42
    by_level = {lvl: sum(c.level == lvl for c in grammar().cards) for lvl in LEVELS}
    assert by_level == {CefrLevel.A0: 3, CefrLevel.A1: 26, CefrLevel.A2: 13}
    # In the order a learner meets them: a level's cards stand together.
    assert [c.level for c in grammar().cards] == sorted(
        (c.level for c in grammar().cards), key=LEVELS.index)


@pytest.mark.parametrize("card", grammar().cards, ids=lambda c: c.key)
def test_each_card_against_its_catalog_entry(card):
    pattern = CATALOG[card.key]
    assert card.title_de == pattern.label_de
    assert card.level == pattern.min_level
    # A short rule (one or two sentences, with its forms); no grading words;
    # English for the help.
    assert len(card.rule_de) <= 200
    assert card.rule_en and card.rule_en != card.rule_de
    # (The arrow isn't in the app's font.)
    for banned in ("falsch", "Fehler", "wrong", "mistake", "→"):
        assert banned not in card.rule_de + card.rule_en
    assert len(card.examples) == 2 and 3 <= len(card.exercises) <= 4
    for e in card.exercises:
        assert e.kind in ("gap", "build", "choice")


def test_every_units_grammar_station_has_its_card():
    cards = {c.key for c in grammar().cards}
    patterns = [s.pattern for t in topics() if t.level.value <= "A2"
                for s in t.steps if s.kind == "grammar"]
    assert patterns and set(patterns) <= cards


def test_the_examples_motions_point_at_words_of_the_sentence():
    assert words_of("Die Rechnung, bitte!") == ["Die", "Rechnung", "bitte"]
    move = Example.model_validate({"de": "Kommst du morgen?", "en": "x",
                                   "motion": "move", "focus": ["Kommst"], "from": 1})
    assert move.start == 1
    Example.model_validate({"de": "Du wohnst hier.", "en": "x", "motion": "light",
                            "focus": ["wohn[st]", "Du"]})
    Example.model_validate({"de": "Der Tisch.", "en": "x", "motion": "article",
                            "focus": ["Der=der", "Tisch=der"]})
    bad = [
        {"motion": "move", "focus": ["geht"], "from": 1},          # not in the sentence
        {"motion": "move", "focus": ["Kommst"], "from": 0},        # starts where it is
        {"motion": "move", "focus": ["Kommst"]},                   # no start
        {"motion": "light", "focus": ["Kommst"], "from": 1},       # from on a light
        {"motion": "light", "focus": ["Komm[st"]},                 # unbalanced
        {"motion": "article", "focus": ["du=den"]},                # not an article
        {"motion": "article", "focus": ["Tisch=der"]},             # not in the sentence
    ]
    for b in bad:
        with pytest.raises(ValidationError):
            Example.model_validate({"de": "Kommst du morgen?", "en": "x"} | b)


def test_a_card_the_catalog_doesnt_know_is_refused():
    raw = GrammarFile.model_validate({"cards": [{
        "key": "nothing.here", "rule_de": "x", "rule_en": "y",
        "examples": [], "exercises": []}]})
    with pytest.raises(ValueError, match="not a pattern"):
        cards_of(raw)
    raw = GrammarFile.model_validate({"cards": [{
        "key": "other.misc", "rule_de": "x", "rule_en": "y",
        "examples": [], "exercises": []}]})
    with pytest.raises(ValueError, match="not a pattern"):
        cards_of(raw)


def test_the_set_is_served_with_its_version_as_etag(client):
    r = client.get("/v1/content/grammar", headers=bearer())
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["cards"]) == 42
    assert body["version"] == version_of(grammar().cards) == grammar().version
    assert r.headers["etag"] == f'"{body["version"]}"'
    assert r.headers["cache-control"] == "private, max-age=3600"
    assert client.get("/v1/content/grammar", headers=bearer() | {
        "If-None-Match": r.headers["etag"]}).status_code == 304
    # A move keeps its start's wire name.
    moves = [e for c in body["cards"] for e in c["examples"] if e["motion"] == "move"]
    assert moves and all(isinstance(e["from"], int) for e in moves)
    assert all("from" not in e or e["from"] is None for c in body["cards"]
               for e in c["examples"] if e["motion"] != "move")


def test_the_manifest_names_the_grammar(client):
    sets = client.get("/v1/content/manifest", headers=bearer()).json()["sets"]
    assert sets["grammar"] == grammar().version


def test_signed_out_gets_nothing(client):
    assert client.get("/v1/content/grammar").status_code == 401


def test_the_version_is_stable_and_follows_the_content():
    cards = [c.card for c in repo_live_cards()]
    assert content_of(cards).version == grammar().version
    changed = [cards[0].model_copy(update={"rule_en": cards[0].rule_en + " Really."}),
               *cards[1:]]
    assert content_of(changed).version != grammar().version


def test_the_first_cards_are_what_they_were_before_they_were_pieces():
    """content/grammar/ (a card as fields and pieces) serves the 26 cards of
    2026-12-18 exactly as app/grammar/content.json held them (kept as a test
    resource): the ten that came on 2026-12-21, the scenes and the signs
    changed nothing in them for an app that doesn't know those."""
    before = cards_of(GrammarFile.model_validate(json.loads(
        (Path(__file__).parent / "snapshots" / "grammar_content_2026_12_18.json")
        .read_text(encoding="utf-8"))))
    now = {c.key: c for c in grammar().cards}
    assert len(before) == 26 and all(now[c.key] == c for c in before)


def test_the_apps_fixture_is_this_content():
    """scripts/pieces.py app-data (or scripts/grammar_app_data.py) writes
    it from the snapshot; run it after a seed that changed a card."""
    if not APP_FIXTURE.parent.parent.exists():
        pytest.skip("the app's checkout isn't beside this one")
    assert json.loads(APP_FIXTURE.read_text()) == grammar().model_dump(mode="json",
                                                                        by_alias=True)
