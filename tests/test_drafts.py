"""What waits for approval (content/drafts/): grammar cards, exercises and units, as right
as what is live, and seen by nobody (app/grammar/drafts.py)."""

import json
import re
import shutil
from pathlib import Path

import pytest

from app.brain.catalog import CATALOG, DRAFTS, KEYS
from app.grammar import checks, drafts
from app.grammar.cards import grammar
from app.grammar.path import load, repo_path
from app.pieces.content import load as load_topics
from app.pieces.content import load_cards, repo_cards, repo_topics
from tests import b1_unit

ROOT = Path(__file__).resolve().parents[1]
UNITS = [checks.unit_of(t) for t in repo_topics() if t.fields.get("course")]
ALL = drafts.drafts()
CARDS = [c.pattern_key for c in repo_cards()]
# (Whichever drafts are left: approving one breaks nothing here.)
NEW = [d.key for d in ALL if d.new]
WAITING = drafts.units()
# A rule that comes with a unit is approved with it.
ALONE = [key for key in NEW if not any(key in drafts.rules_of(u.id) for u in WAITING)]


def test_the_drafts_hold_every_rule_of_the_live_content():
    report = drafts.check_all(repo_path(), UNITS, CARDS)
    assert [f"{i.path}: {i.message}" for i in report.errors + report.warnings] == []


def test_each_has_a_short_rule_and_two_rounds_of_exercises():
    for d in ALL:
        if d.more:  # exercises alone, for a card that stays as it is
            continue
        # Two rounds at the level it is learnt at (a fuller card brings them on
        # top of what is live).
        assert len(d.practice) >= 12, d.key
        assert len(d.card.fields["rule_de"]) <= 200, d.key
        for banned in ("falsch", "Fehler", "wrong", "mistake", "→"):
            assert banned not in d.card.fields["rule_de"] + d.card.fields["rule_en"]


@pytest.mark.parametrize("key,forms", [
    ("case.pronoun", {"sie", "ihr", "es", "uns", "euch", "ihnen", "Sie", "Ihnen"}),
    ("question.word", {"Wen", "Wem", "Warum", "Wie viel", "Wie viele", "Wie oft",
                       "Wie lange"})])
def test_a_fuller_card_asks_for_the_forms_that_were_missing(key, forms):
    for d in ALL:
        if d.key == key:
            assert forms <= {p["data"]["options"][0] for p in d.practice if p["type"] == "gap"}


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
    new |= {d.card.fields["rule_de"] for d in ALL if not d.more}
    assert new or not ALL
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
                    ignore=shutil.ignore_patterns("snapshot"))
    return tmp_path / "content"


@pytest.mark.parametrize("key", ALONE)
def test_an_approved_card_is_one_of_the_live_files(copy, key):
    [place] = [p for p in drafts.places(copy) if p.step.pattern == key]
    drafts.approve(key, copy)
    cards = [c.pattern_key for c in load_cards(copy)]
    assert len(cards) == len(CARDS) + 1 and key in cards
    # A level's cards stand together.
    levels = [(CATALOG | DRAFTS)[k].min_level for k in cards]
    assert levels == sorted(levels, key=checks.LEVELS.index)
    steps = load(copy / "path.json")
    at = [s.pattern for s in steps]
    assert at.index(key) + 1 == at.index(place.before)
    assert all(at.index(need) < at.index(key) for need in place.step.needs)
    waiting = [d.key for d in drafts.drafts(copy)]
    assert key not in waiting and len(waiting) == len(ALL) - 1
    assert (copy / "practice" / f"{key}.jsonl").is_file()
    # The path with it, and the drafts that are left, is still right.
    assert checks.path_report(steps, cards, UNITS, drafts=[key]).errors == ()


def test_all_of_them_approved_one_after_the_other(copy):
    phrases = [p for f in ("path.json", "drafts/path.json")
               for p in json.loads((copy / f).read_text()).get("phrases", [])]
    for unit in WAITING:
        drafts.approve_unit(unit.id, copy)
    for d in drafts.drafts(copy):
        drafts.approve(d.key, copy)
    assert drafts.drafts(copy) == () and drafts.places(copy) == () and drafts.units(copy) == ()
    cards = [c.pattern_key for c in load_cards(copy)]
    assert len(cards) == len(CARDS) + len(NEW)
    steps = load(copy / "path.json")
    units = [checks.unit_of(t) for t in load_topics(copy) if t.fields.get("course")]
    assert len(units) == len(UNITS) + len(WAITING)
    assert checks.path_report(steps, cards, units, drafts=list(DRAFTS)).errors == ()
    # (A unit's phrases go with it, before those of the rules that come later.)
    assert sorted(json.loads((copy / "path.json").read_text())["phrases"],
                  key=json.dumps) == sorted(phrases, key=json.dumps)
    assert [s.pattern for s in steps] == [
        s.pattern for s in drafts.with_drafts(repo_path(), drafts.places())]
    # A fuller card takes the place of the one that was there.
    for d in ALL:
        raw = json.loads((copy / "grammar" / f"{d.key}.json").read_text(encoding="utf-8"))
        assert raw["rule_de"] == d.card.fields["rule_de"]


def test_exercises_alone_go_under_the_card_that_is_live(copy):
    """More exercises for a card that stays as it is: no card file, nothing on
    the path, no pattern to unmark."""
    for d in [d for d in ALL if d.more]:
        assert d.key in CARDS and d.key not in DRAFTS
        live = copy / "practice" / f"{d.key}.jsonl"
        before = live.read_text(encoding="utf-8").splitlines() if live.is_file() else []
        card = (copy / "grammar" / f"{d.key}.json").read_bytes()
        assert drafts.approve(d.key, copy) == [f"content/practice/{d.key}.jsonl"]
        assert live.read_text(encoding="utf-8").splitlines() == [*before, *d.lines]
        assert (copy / "grammar" / f"{d.key}.json").read_bytes() == card
        assert d.key not in [w.key for w in drafts.drafts(copy)]
        assert [c.pattern_key for c in load_cards(copy)] == CARDS


def test_wohin_oder_wo_waits_with_six_exercises():
    """The first pieces of grammar.place (2026-12-23): two pictures or two words
    to choose from, each way asked for both cases."""
    waiting, = [d for d in ALL if d.key == "case.two_way_preposition"] or [None]
    if waiting is None:  # approved by now
        return
    assert waiting.more and [p["type"] for p in waiting.practice] == ["grammar.place"] * 6
    asked = [(p["data"]["ask"], p["data"]["answer"]) for p in waiting.practice]
    assert sorted(set(asked)) == [("article", "inside"), ("article", "into"),
                                  ("picture", "inside"), ("picture", "into")]
    assert {p["level"] for p in waiting.practice} == {"A2"}


def test_a_card_that_isnt_a_draft_cant_be_approved(copy):
    with pytest.raises(ValueError, match="no draft"):
        drafts.approve("case.accusative", copy)


def test_exercises_for_a_card_that_isnt_there_are_refused(copy):
    (copy / "drafts" / "practice").mkdir(exist_ok=True)
    (copy / "drafts" / "practice" / "case.genitive.jsonl").write_text("{}\n")
    with pytest.raises(ValueError, match="has no card"):
        drafts.drafts(copy)


# (A rule the tutor listens for already has its pattern, and no mark to lose.)
@pytest.mark.parametrize("key", [key for key in NEW if key in DRAFTS])
def test_the_mark_goes_from_its_pattern_alone(key):
    source = (ROOT / "app" / "brain" / "catalog.py").read_text(encoding="utf-8")
    out = drafts.without_mark(source, key)
    assert out.count("draft=True") == source.count("draft=True") - 1
    space: dict = {}
    exec(compile(out, "catalog.py", "exec"), space)  # noqa: S102 (our own file)
    assert key in space["CATALOG"] and key not in space["DRAFTS"]
    assert set(space["DRAFTS"]) == set(DRAFTS) - {key}
    assert space["KEYS"] == KEYS
    with pytest.raises(ValueError, match="isn't marked"):
        drafts.without_mark(out, key)


# ---- A unit that waits -------------------------------------------------------------------------

@pytest.fixture
def with_unit(copy):
    """The made-up unit of B1 (tests/b1_unit.py) as the only draft, before any real one."""
    shutil.rmtree(copy / "drafts")
    b1_unit.take_out_the_real(copy)
    b1_unit.as_draft(copy)
    return copy


def found(root: Path) -> list[str]:
    report = drafts.check_all(b1_unit.path_to_a2(), [u for u in UNITS if u.level <= "A2"],
                              [c for c in CARDS if c not in b1_unit.real_rules()], root)
    return [f"{i.rule}: {i.path}" for i in report.errors]


def test_a_unit_is_held_to_the_rules_of_a_live_one(with_unit, monkeypatch):
    monkeypatch.setattr(drafts, "DRAFTS", {})  # (the real drafts aren't in this copy)
    # (Nor is any rule of a real unit: nobody learns those yet.)
    later = {k: CATALOG[k] for k in b1_unit.real_rules() - {b1_unit.RULE}}
    monkeypatch.setattr(checks, "CATALOG", {k: p for k, p in CATALOG.items() if k not in later})
    monkeypatch.setattr(checks, "DRAFTS", DRAFTS | later)
    assert found(with_unit) == []
    # What it uses of a later unit is listed, with why.
    path = with_unit / "drafts" / "path.json"
    path.write_text(json.dumps({"steps": [b1_unit.STEP]}))
    assert {f.split(":")[0] for f in found(with_unit)} == {"says_nothing_above_its_level"}
    b1_unit.as_draft(with_unit)
    # An error in one of its pieces is found, and a rule without its step.
    unit = b1_unit.unit_file()
    unit["pieces"][0]["data"]["words"][0]["article"] = "die"
    (with_unit / "drafts" / "topics" / f"{b1_unit.UNIT}.json").write_text(json.dumps(unit))
    assert [f.split(":")[0] for f in found(with_unit)] == ["article_fits"]
    b1_unit.as_draft(with_unit)
    path.write_text(json.dumps({"steps": [], "phrases": [b1_unit.PHRASE]}))
    assert "a_place_for_every_draft: content/drafts" in found(with_unit)


def test_a_unit_is_approved_with_its_rules(with_unit):
    with pytest.raises(ValueError, match=f"comes with the unit {b1_unit.UNIT}"):
        drafts.approve(b1_unit.RULE, with_unit)
    before = [t.id for t in load_topics(with_unit)]
    moved = drafts.approve_unit(b1_unit.UNIT, with_unit)
    assert moved == [f"content/topics/{b1_unit.UNIT}.json",
                     f"content/grammar/{b1_unit.RULE}.json",
                     f"content/practice/{b1_unit.RULE}.jsonl"]
    # After every topic that is there: none of them moves.
    assert [t.id for t in load_topics(with_unit)] == [*before, b1_unit.UNIT]
    assert [c.pattern_key for c in load_cards(with_unit)] == [
        *(c for c in CARDS if c not in b1_unit.real_rules()), b1_unit.RULE]
    steps = load(with_unit / "path.json")
    assert steps == (*b1_unit.path_to_a2(), b1_unit.step())
    assert json.loads((with_unit / "path.json").read_text())["phrases"][-1] == b1_unit.PHRASE
    assert (drafts.units(with_unit), drafts.drafts(with_unit), drafts.places(with_unit)) == (
        (), (), ())
