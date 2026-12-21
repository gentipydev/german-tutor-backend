"""The grammar cards that wait for approval (content/drafts/): as right as what
is live, and seen by nobody (app/grammar/drafts.py)."""

import json
import re
import shutil
from pathlib import Path

import pytest

from app.brain.catalog import CATALOG, DRAFTS, KEYS
from app.grammar import checks, drafts
from app.grammar.cards import grammar
from app.grammar.path import load, repo_path
from app.pieces.content import load_cards, repo_cards, repo_topics

ROOT = Path(__file__).resolve().parents[1]
UNITS = [checks.unit_of(t) for t in repo_topics() if t.fields["level"] in ("A0", "A1", "A2")]
ALL = drafts.drafts()
CARDS = [c.pattern_key for c in repo_cards()]


def test_the_drafts_hold_every_rule_of_the_live_content():
    report = drafts.check_all(repo_path(), UNITS, CARDS)
    assert [f"{i.path}: {i.message}" for i in report.errors + report.warnings] == []


def test_what_was_asked_for_is_there():
    assert set(DRAFTS) == {"pronoun.subject", "phrase.polite_request", "phrase.es_gibt",
                           "time.clock_date", "negation.nicht_position", "connector.adverb"}
    assert {d.key for d in ALL if not d.new} == {"question.word", "case.pronoun"}
    for d in ALL:
        # Two rounds at the level it is learnt at (a fuller card brings them on
        # top of what is live).
        assert len(d.practice) >= 12, d.key
        assert len(d.card.fields["rule_de"]) <= 200, d.key
        for banned in ("falsch", "Fehler", "wrong", "mistake", "→"):
            assert banned not in d.card.fields["rule_de"] + d.card.fields["rule_en"]
    # All persons, in both cases.
    [pronouns] = [d for d in ALL if d.key == "case.pronoun"]
    answers = {p["data"]["options"][0] for p in pronouns.practice if p["type"] == "gap"}
    assert {"sie", "ihr", "es", "uns", "euch", "ihnen", "Sie", "Ihnen"} <= answers
    [questions] = [d for d in ALL if d.key == "question.word"]
    answers = {p["data"]["options"][0] for p in questions.practice if p["type"] == "gap"}
    assert {"Wen", "Wem", "Warum", "Wie viel", "Wie viele", "Wie oft", "Wie lange"} <= answers


def test_ids_that_are_there_stay():
    live = {c.pattern_key: c for c in repo_cards()}
    for d in ALL:
        ids = [p.id for p in d.card.pieces]
        assert len(set(ids)) == len(ids)
        if d.key in live:
            assert [p.id for p in live[d.key].pieces] == ids
    external = [p["external_id"] for d in ALL for p in d.practice]
    assert len(set(external)) == len(external)


def test_their_notebook_text_is_as_the_others():
    for key, p in DRAFTS.items():
        assert not p.heard and p.min_level is not None
        assert '"' not in p.description and p.label_de and p.description_de
        text = p.label_de + " " + p.description_de
        assert '"' not in text and "'" not in text, key
        assert text.count("„") == text.count("“"), key
        outside = re.sub(r"„[^“]*“", "", text)
        assert not re.search(r"\b(du|Sie|dein\w*|Ihr\w*|Ihnen)\b", outside), key


# ---- Nobody sees them --------------------------------------------------------------------

def test_nothing_that_serves_or_speaks_knows_of_them():
    from app.brain.analyzer import ANALYZE_PROMPT

    assert not set(DRAFTS) & (set(CATALOG) | set(KEYS) | set(CARDS))
    assert not set(DRAFTS) & {c.key for c in grammar().cards}
    assert not set(DRAFTS) & {s.pattern for s in repo_path()}
    for key, p in DRAFTS.items():
        assert key not in ANALYZE_PROMPT and p.description not in ANALYZE_PROMPT


def test_their_sentences_are_nowhere_but_in_the_drafts():
    """Not in the content that is seeded, its snapshot, a migration, or what the
    app's fixtures are made of."""
    new = {t for d in ALL for p in d.practice for t in drafts.german(p["type"], p["data"])}
    new |= {d.card.fields["rule_de"] for d in ALL}
    assert len(new) > 100
    for folder, pattern in (("content/grammar", "*.json"), ("content/snapshot", "**/*.json"),
                            ("content/topics", "*.json"), ("supabase/migrations", "*.sql"),
                            ("catalog", "**/*.json")):
        for file in (ROOT / folder).glob(pattern):
            text = file.read_text(encoding="utf-8")
            assert not [t for t in new if len(t) > 24 and t in text], file


# ---- Approving one -----------------------------------------------------------------------

@pytest.fixture
def copy(tmp_path):
    shutil.copytree(ROOT / "content", tmp_path / "content",
                    ignore=shutil.ignore_patterns("snapshot", "topics"))
    return tmp_path / "content"


def test_an_approved_card_is_one_of_the_live_files(copy):
    drafts.approve("phrase.es_gibt", copy)
    cards = [c.pattern_key for c in load_cards(copy)]
    assert len(cards) == len(CARDS) + 1 and "phrase.es_gibt" in cards
    # A level's cards stand together.
    levels = [(CATALOG | DRAFTS)[k].min_level for k in cards]
    assert levels == sorted(levels, key=checks.LEVELS.index)
    steps = load(copy / "path.json")
    at = [s.pattern for s in steps]
    assert at.index("negation.nicht_kein") < at.index("phrase.es_gibt")
    assert at.index("phrase.es_gibt") + 1 == at.index("article.possessive")
    waiting = [d.key for d in drafts.drafts(copy)]
    assert "phrase.es_gibt" not in waiting and len(waiting) == len(ALL) - 1
    assert (copy / "practice" / "phrase.es_gibt.jsonl").is_file()
    # The path with it, and the drafts that are left, is still right.
    assert checks.path_report(steps, cards, UNITS, drafts=["phrase.es_gibt"]).errors == ()


def test_all_of_them_approved_one_after_the_other(copy):
    for key in [d.key for d in ALL]:
        drafts.approve(key, copy)
    assert drafts.drafts(copy) == () and drafts.places(copy) == ()
    cards = [c.pattern_key for c in load_cards(copy)]
    assert len(cards) == len(CARDS) + len(DRAFTS)
    steps = load(copy / "path.json")
    assert checks.path_report(steps, cards, UNITS, drafts=list(DRAFTS)).errors == ()
    assert [s.pattern for s in steps] == [
        s.pattern for s in drafts.with_drafts(repo_path(), drafts.places())]
    # A fuller card takes the place of the one that was there.
    raw = json.loads((copy / "grammar" / "question.word.json").read_text(encoding="utf-8"))
    assert "wie oft" in raw["rule_de"]


def test_a_card_that_isnt_a_draft_cant_be_approved(copy):
    with pytest.raises(ValueError, match="no draft"):
        drafts.approve("case.accusative", copy)


def test_the_mark_goes_from_its_pattern_alone():
    source = (ROOT / "app" / "brain" / "catalog.py").read_text(encoding="utf-8")
    out = drafts.without_mark(source, "phrase.es_gibt")
    assert out.count("draft=True") == source.count("draft=True") - 1
    space: dict = {}
    exec(compile(out, "catalog.py", "exec"), space)  # noqa: S102 (our own file)
    assert "phrase.es_gibt" in space["CATALOG"] and "phrase.es_gibt" not in space["DRAFTS"]
    assert set(space["DRAFTS"]) == set(DRAFTS) - {"phrase.es_gibt"}
    assert space["KEYS"] == KEYS
    with pytest.raises(ValueError, match="isn't marked"):
        drafts.without_mark(out, "phrase.es_gibt")
