"""When a pattern is mastered in speaking, when it is looked at again, and
what the analyzer checks for a correct use. The stricter rules are for A0 to
A2; for B1 to C2 everything is as it was."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.analyzer import MAX_RIGHT, clean
from app.brain.exchanges import Exchange
from app.brain.mastery import GRAMMAR_LEVELS, OVER_DAYS, THREE_TALKS, rule_for
from app.brain.memory import (
    MAX_ACTIVE,
    MAX_IMPROVING,
    Example,
    LearnerMemory,
    PatternMemory,
    PatternState,
    fold_patterns,
    snapshot,
)
from app.brain.repository import InMemoryMemories, StoredFinding, tally
from app.learners.schemas import CefrLevel, Learner
from app.sessions.transcript import Turn
from tests.conftest import FakeTextModel
from tests.test_brain_analyzer import LESSON, brain, play, result
from tests.test_brain_review import review, slips, verdict

T0 = datetime(2026, 12, 1, 12, tzinfo=UTC)
KEY = "case.accusative"


def day(n: float) -> datetime:
    return T0 + timedelta(days=n)


def talks(*days: float, uses: int = 2, rule=OVER_DAYS,
          states: dict[str, PatternState] | None = None) -> PatternState:
    """A pattern that slipped once, then a clean conversation on each day."""
    states = states if states is not None else fold_patterns(
        {}, slips(KEY), {}, session_id=uuid4(), at=T0, rule=rule)
    for d in days:
        fold_patterns(states, {}, {KEY: uses}, session_id=uuid4(), at=day(d), rule=rule)
    return states[KEY]


# ---- Which rule ------------------------------------------------------------------------

def test_the_stricter_rule_is_for_the_grammar_levels_alone():
    assert GRAMMAR_LEVELS == {CefrLevel.A0, CefrLevel.A1, CefrLevel.A2}
    for level in CefrLevel:
        assert rule_for(level) is (OVER_DAYS if level in GRAMMAR_LEVELS else THREE_TALKS)


# ---- Mastered, for A0 to A2 --------------------------------------------------------------

def test_three_clean_calls_with_one_use_each_are_not_enough():
    assert talks(1, 5, 9, uses=1).status == "improving"


def test_enough_uses_in_one_day_are_not_enough():
    s = talks(1, 1.01, 1.02, 1.03, uses=5)
    assert (s.status, s.clean_days, s.clean_uses, s.clean_sessions) == ("improving", 1, 20, 4)


def test_three_days_in_a_row_are_too_close_together():
    assert talks(1, 2, 3, uses=3).status == "improving"


def test_enough_uses_on_enough_days_over_a_week_are_mastered():
    s = talks(1, 4, 8, uses=2)
    assert (s.status, s.clean_days, s.clean_uses) == ("resolved", 3, 6)
    assert s.resolved_at == day(8)
    assert s.clean_since == day(1) and s.last_clean_at == day(8)


def test_a_slip_starts_the_evidence_again():
    states = {KEY: talks(1, 4)}
    fold_patterns(states, slips(KEY), {}, session_id=uuid4(), at=day(5), rule=OVER_DAYS)
    s = states[KEY]
    assert (s.status, s.clean_sessions, s.clean_uses, s.clean_days) == ("active", 0, 0, 0)
    assert s.clean_since is None and s.last_clean_at is None
    assert talks(9, states=states).status == "improving"


def test_the_day_is_the_conversations_not_the_reviews():
    """A review that comes late (the server slept) counts the day they spoke."""
    states = fold_patterns({}, slips(KEY), {}, session_id=uuid4(), at=T0, rule=OVER_DAYS)
    for d in (1, 4, 8):  # all three reviewed on the ninth day
        fold_patterns(states, {}, {KEY: 2}, session_id=uuid4(), at=day(9),
                      spoken_at=day(d), rule=OVER_DAYS)
    assert (states[KEY].status, states[KEY].clean_days) == ("resolved", 3)


def test_for_b1_and_above_three_clean_talks_master_a_pattern_as_before():
    s = talks(1, 1.1, 1.2, uses=1, rule=THREE_TALKS)
    assert (s.status, s.recheck_at) == ("resolved", None)


# ---- Looked at again -----------------------------------------------------------------------

def test_a_mastered_pattern_is_looked_at_again_later_and_later():
    s = talks(1, 4, 8)
    assert s.recheck_at == day(8 + 28)
    # Used right before then: nothing to confirm yet.
    assert talks(20, states={KEY: s}).recheck_at == day(36)
    # Used right once it was due: confirmed, and due again after twice as long.
    s = talks(40, states={KEY: s})
    assert s.status == "resolved" and s.recheck_at == day(40 + 2 * (40 - 8))
    # Never more than half a year apart.
    s = talks(400, states={KEY: s})
    assert s.recheck_at == day(400 + 180)


def test_a_mastered_pattern_that_slips_is_practised_again():
    states = {KEY: talks(1, 4, 8)}
    fold_patterns(states, slips(KEY), {}, session_id=uuid4(), at=day(40), rule=OVER_DAYS)
    s = states[KEY]
    assert (s.status, s.resolved_at, s.recheck_at) == ("active", None, None)


def test_a_pattern_mastered_by_the_old_rule_keeps_its_place_and_gets_a_recheck():
    s = PatternState(KEY, occurrences=2, sessions_seen=1, clean_sessions=3, status="resolved")
    s = talks(1, uses=1, states={KEY: s})
    assert s.status == "resolved" and s.recheck_at == day(1 + 28)


# ---- What the analyzer checks --------------------------------------------------------------

KEYS = ["word_order.verb_second", "case.accusative", "gender.noun", "plural.noun",
        "conjugation.ending", "preposition.choice", "case.dative_preposition",
        "separable.prefix"]


def many(status: str, keys: list[str]) -> list[PatternMemory]:
    return [PatternMemory(k, 5 - i % 3, 2, status, (Example("a", "b"),), day(-i))
            for i, k in enumerate(keys)]


def test_the_prompts_list_stays_short_while_every_pattern_is_watched():
    memory = snapshot(many("active", KEYS[:5]) + many("improving", KEYS[5:]), [],
                      word_count=0, sessions=3, seconds=60, now=T0)
    assert len(memory.patterns) == MAX_ACTIVE and len(memory.improving) == MAX_IMPROVING
    assert set(memory.watched) == set(KEYS)


def test_a_mastered_pattern_is_watched_only_when_it_is_due():
    memory = snapshot(many("active", KEYS[:1]), [], word_count=0, sessions=3, seconds=60,
                      now=T0, due_again=[KEYS[1]])
    assert set(memory.watched) == {KEYS[0], KEYS[1]}
    assert [p.key for p in (*memory.patterns, *memory.improving)] == KEYS[:1]


def memory_of(level: CefrLevel) -> tuple[FakeTextModel, LearnerMemory]:
    return FakeTextModel().reply(result()), snapshot(
        many("active", KEYS[:5]) + many("improving", KEYS[5:]), [],
        word_count=0, sessions=3, seconds=60, now=T0)


@pytest.mark.parametrize(("level", "known"), [
    (CefrLevel.A1, set(KEYS)), (CefrLevel.A2, set(KEYS)), (CefrLevel.B1, None),
    (CefrLevel.C2, None)])
def test_every_pattern_is_checked_for_a_correct_use_at_a0_to_a2(level, known):
    model, memory = memory_of(level)
    b, *_ = brain(model, memory=memory)
    b.learner = Learner(id=uuid4(), level=level)
    play(b, *LESSON)
    line = model.calls[0]["input"].splitlines()[0]
    asked = set(line.removeprefix("KNOWN: ").split(", "))
    if known is None:  # as before: the few of the prompt
        known = {p.key for p in (*memory.patterns, *memory.improving)}
        assert len(known) == MAX_ACTIVE + MAX_IMPROVING
    assert asked == known


def test_a_long_list_of_correct_uses_is_not_cut_short_for_them():
    ex = Exchange(1, (1,), "", "Ich habe heute einen Hund gesehen", "Schön!")
    raw = result(right=KEYS)
    assert len(clean(raw, ex).right) == MAX_RIGHT
    assert clean(raw, ex, watched=KEYS).right == KEYS


# ---- What is kept of it ----------------------------------------------------------------------

def test_a_watched_pattern_is_kept_in_the_exchanges_own_row():
    """Many patterns are checked now: a row for each correct use would make
    the table grow several times faster."""
    model, memory = FakeTextModel().reply(result(right=KEYS)), snapshot(
        many("active", KEYS[:5]) + many("improving", KEYS[5:]), [],
        word_count=0, sessions=3, seconds=60, now=T0)
    repo = InMemoryMemories()
    b, *_ = brain(model, memory=memory, repo=repo)
    play(b, *LESSON)
    [rows] = repo.findings.values()
    shown = {p.key for p in (*memory.patterns, *memory.improving)}
    assert {f.pattern_key for f in rows if f.kind == "correct_use"} == shown
    [exchange] = [f for f in rows if f.kind == "exchange"]
    assert set(exchange.payload["right"]) == set(KEYS) - shown
    assert tally(rows)[1] == dict.fromkeys(KEYS, 1)


def test_an_exchange_from_before_has_no_list():
    rows = [StoredFinding(1, 1, 0, "exchange", None, {"seqs": [1]}, None),
            StoredFinding(2, 1, 0, "correct_use", KEY, {}, None)]
    assert tally(rows)[1] == {KEY: 1}


# ---- The review ------------------------------------------------------------------------------

# (Replies of more than two words: a shorter one is a "Mhm", and the learner's
# turns around it are one.)
TURNS = [Turn(0, "tutor", "Was siehst du heute?"),
         Turn(1, "learner", "Ich sehe einen Hund heute."),
         Turn(2, "tutor", "Schön! Und was hast du?"),
         Turn(3, "learner", "Ja, ich habe auch einen Hund."),
         Turn(4, "tutor", "Toll! Wie heißt dein Hund?")]


def reviewed(level: CefrLevel, states: dict[str, PatternState], started: datetime,
             right=(KEY, KEY)) -> InMemoryMemories:
    mia = Learner(id=uuid4(), level=level)
    repo = InMemoryMemories()
    repo.patterns[mia.id] = dict(states)
    sid = uuid4()
    repo.add_session(sid, mia, TURNS, started_at=started, ended_at=started)
    model = FakeTextModel()
    for key in right:
        model.reply(result(right=[key]))
    model.reply(verdict())
    assert review(repo, model, sid) == "done"
    repo.mia, repo.model = mia, model
    return repo


@pytest.mark.parametrize(("level", "status"), [
    (CefrLevel.A2, "improving"), (CefrLevel.B1, "resolved")])
def test_the_review_folds_by_the_level_of_the_conversation(level, status):
    now = datetime.now(UTC)
    before = PatternState(KEY, occurrences=1, sessions_seen=1, correct_uses=2,
                          clean_sessions=2, clean_uses=2, clean_days=2, status="improving",
                          clean_since=now - timedelta(days=2),
                          last_clean_at=now - timedelta(days=1))
    repo = reviewed(level, {KEY: before}, now)
    assert repo.patterns[repo.mia.id][KEY].status == status


def test_the_review_checks_every_pattern_in_what_the_live_analyzer_missed():
    states = {k: PatternState(k, 2, 1, status="active", last_seen_at=T0) for k in KEYS}
    repo = reviewed(CefrLevel.A1, states, datetime.now(UTC))
    known = repo.model.calls[0]["input"].splitlines()[0]
    assert set(known.removeprefix("KNOWN: ").split(", ")) == set(KEYS)
    # For B1 and above: only what slipped in this conversation, as before.
    repo = reviewed(CefrLevel.B1, states, datetime.now(UTC))
    assert repo.model.calls[0]["input"].splitlines()[0] == "KNOWN: none"


def test_watched_is_asked_of_the_repository():
    mia = Learner(id=uuid4(), level=CefrLevel.A1)
    repo = InMemoryMemories()
    now = datetime.now(UTC)
    repo.patterns[mia.id] = {
        "case.accusative": PatternState("case.accusative", 1, 1, status="active"),
        "gender.noun": PatternState("gender.noun", 1, 1, status="improving"),
        "plural.noun": PatternState("plural.noun", 1, 1, status="resolved",
                                    recheck_at=now - timedelta(days=1)),
        "separable.prefix": PatternState("separable.prefix", 1, 1, status="resolved",
                                         recheck_at=now + timedelta(days=9)),
        "other.misc": PatternState("other.misc", 1, 1, status="active")}
    assert set(asyncio.run(repo.watched(mia.id))) == {
        "case.accusative", "gender.noun", "plural.noun"}
