"""When a pattern is mastered in speaking, when it is looked at again, and
what the analyzer checks for a correct use. The stricter rules are for A0 to
A2, and for B1 with the course, and have columns of their own; the old count goes
on beside them as the backend of 2026-12-21 (main fb613d0) wrote it."""

import asyncio
import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.analyzer import MAX_RIGHT, clean
from app.brain.exchanges import Exchange
from app.brain.mastery import OVER_DAYS, holds, mastered, old_mark, rule_for, standing
from app.brain.memory import (
    MAX_ACTIVE,
    MAX_EXAMPLES,
    MAX_IMPROVING,
    Example,
    LearnerMemory,
    PatternMemory,
    PatternState,
    fold_patterns,
    snapshot,
)
from app.brain.repository import InMemoryMemories, StoredFinding, tally, watched_uses
from app.core.course import BEGINNERS
from app.learners.schemas import CefrLevel, Learner
from app.sessions.transcript import Turn
from tests.conftest import FakeTextModel, settings
from tests.test_brain_analyzer import LESSON, brain, play, result
from tests.test_brain_review import review, slips, verdict

T0 = datetime(2026, 12, 1, 12, tzinfo=UTC)
KEY = "case.accusative"


def day(n: float) -> datetime:
    return T0 + timedelta(days=n)


def slipped(d: float = 0, states: dict[str, PatternState] | None = None,
            reviewed: float | None = None) -> dict[str, PatternState]:
    """A conversation on day `d` in which it went wrong, reviewed then or later."""
    return fold_patterns({} if states is None else states, slips(KEY), {}, session_id=uuid4(),
                         at=day(d if reviewed is None else reviewed), spoken_at=day(d),
                         rule=OVER_DAYS)


def talks(*days: float, uses: int = 2, states: dict[str, PatternState] | None = None,
          reviewed: float | None = None) -> PatternState:
    """A pattern that slipped once, then a clean conversation on each day. (Its
    uses are named in the exchanges' rows, as most are.)"""
    states = slipped() if states is None else states
    for d in days:
        fold_patterns(states, {}, {}, session_id=uuid4(),
                      at=day(d if reviewed is None else reviewed), spoken_at=day(d),
                      rule=OVER_DAYS, also={KEY: uses})
    return states[KEY]


# ---- Which rule ------------------------------------------------------------------------

def learner(level: CefrLevel, came: datetime | None = None) -> Learner:
    return Learner(id=uuid4(), level=level, edited_at={"level": came} if came else {})


def test_the_stricter_rule_is_for_a0_to_a2_alone():
    for level in CefrLevel:
        assert rule_for(settings(), learner(level, day(3))) is (
            OVER_DAYS if level in BEGINNERS else None)


def test_with_the_course_it_is_for_b1_too():
    on = settings(course_levels="A0,A1,A2,B1")
    assert rule_for(on, learner(CefrLevel.B1, day(3))) == replace(OVER_DAYS, came=day(3))
    assert rule_for(on, learner(CefrLevel.B1)) == OVER_DAYS
    # Nobody else's changes.
    assert rule_for(on, learner(CefrLevel.A2, day(3))) is OVER_DAYS
    assert rule_for(on, learner(CefrLevel.B2, day(3))) is None


def test_while_it_is_early_it_is_for_the_early_ones_alone():
    mine, theirs = learner(CefrLevel.B1), learner(CefrLevel.B1)
    early = settings(course_levels_early="B1", admin_user_ids=str(mine.id))
    assert rule_for(early, mine) == OVER_DAYS and rule_for(early, theirs) is None


# ---- Mastered, for A0 to A2 --------------------------------------------------------------

def test_three_clean_calls_with_one_use_each_are_not_enough():
    assert standing(talks(1, 5, 9, uses=1)) == "improving"


def test_enough_uses_in_one_day_are_not_enough():
    s = talks(1, 1.01, 1.02, 1.03, uses=5)
    assert (standing(s), s.clean_days, s.clean_uses) == ("improving", 1, 20)


def test_three_days_in_a_row_are_too_close_together():
    assert standing(talks(1, 2, 3, uses=3)) == "improving"


def test_enough_uses_on_enough_days_over_a_week_are_mastered():
    s = talks(1, 4, 8)
    assert (standing(s), s.clean_days, s.clean_uses) == ("resolved", 3, 6)
    assert s.resolved_at == day(8)
    assert s.clean_since == day(1) and s.last_clean_at == day(8)


def test_a_week_is_seven_days_not_so_many_seconds():
    """Monday evening, Thursday, and Monday a little earlier in the evening."""
    assert standing(talks(1.2, 4, 8.1)) == "resolved"


def test_a_slip_starts_the_evidence_again():
    states = {KEY: talks(1, 4)}
    s = slipped(5, states)[KEY]
    assert (standing(s), s.clean_uses, s.clean_days) == ("active", 0, 0)
    assert s.clean_since is None and s.last_clean_at is None
    assert standing(talks(9, states=states)) == "improving"


def test_the_day_is_the_conversations_not_the_reviews():
    """A review that comes late (the server slept) counts the day they spoke."""
    s = talks(1, 4, 8, reviewed=9)
    assert (standing(s), s.clean_days) == ("resolved", 3)


# ---- Conversations reviewed in another order than they were held ------------------------------

def test_a_clean_talk_from_before_the_slip_says_nothing():
    """The first call's review failed and came after the second's, in which it
    went wrong: it still has to come back."""
    states = slipped(3, reviewed=3)
    s = talks(2.9, states=states, reviewed=3.1)
    assert (standing(s), s.clean_uses) == ("active", 0)


def test_a_late_slip_leaves_what_came_after_it():
    states = slipped(0)
    talks(5, 9, states=states)
    s = slipped(4, states, reviewed=10)[KEY]
    assert (standing(s), s.clean_uses, s.clean_days) == ("improving", 4, 2)
    # One in the middle of them takes it all: there is no telling what is left.
    s = slipped(7, states, reviewed=11)[KEY]
    assert (standing(s), s.clean_uses) == ("active", 0)


def test_a_second_talk_of_a_day_already_counted_is_no_new_day():
    assert talks(6, 8, 6.2, uses=1).clean_days == 2


# ---- Looked at again -----------------------------------------------------------------------

def test_a_mastered_pattern_is_looked_at_again_later_and_later():
    s = talks(1, 4, 8)
    assert s.recheck_at == day(8 + 28)
    # Used right before then: nothing to confirm yet.
    assert talks(20, states={KEY: s}).recheck_at == day(36)
    # Used right once it was due: confirmed, and due again after twice as long.
    s = talks(40, states={KEY: s})
    assert standing(s) == "resolved" and s.recheck_at == day(40 + 2 * (40 - 8))
    # Never more than half a year apart.
    s = talks(400, states={KEY: s})
    assert s.recheck_at == day(400 + 180)


def test_a_mastered_pattern_that_slips_is_practised_again():
    s = slipped(40, {KEY: talks(1, 4, 8)})[KEY]
    assert (standing(s), s.resolved_at, s.recheck_at) == ("active", None, None)


def before(**kw) -> PatternState:
    """A row of the backend before, mastered by the old count."""
    return PatternState(KEY, **({"occurrences": 2, "sessions_seen": 1, "correct_uses": 3,
                                 "clean_sessions": 3, "status": "resolved",
                                 "last_seen_at": day(-20), "updated_at": day(-12)} | kw))


def test_a_pattern_mastered_by_the_old_count_keeps_its_mark_and_gets_its_looks():
    s = before()
    assert standing(s) == "resolved"
    s = talks(20, uses=1, states={KEY: s})
    # Since the last slip, forty days before: twice as long again.
    assert standing(s) == "resolved" and s.recheck_at == day(20 + 80)
    s = talks(110, uses=1, states={KEY: s})
    assert standing(s) == "resolved" and s.recheck_at == day(110 + 180)
    # Until it slips: then it takes the evidence.
    states = slipped(120, {KEY: s})
    assert standing(states[KEY]) == "active"
    assert standing(talks(121, states=states)) == "improving"


def test_one_that_was_getting_better_by_the_old_count_still_is():
    assert standing(before(clean_sessions=2, status="improving")) == "improving"
    assert standing(before(clean_sessions=0, status="active")) == "active"


def test_without_a_level_change_a_row_reads_as_it_always_did():
    """`standing` as it was before B1 had a course, word for word, for every kind of row:
    nobody at A0 to A2 gains or loses a mark by it."""
    def before(p: PatternState) -> str:
        still = p.clean_after is not None and p.clean_after == p.occurrences
        untouched = p.slipped_at is None and p.last_clean_at is None
        if still if p.resolved_at is not None else p.status == "resolved" and untouched:
            return "resolved"
        if p.last_clean_at is not None and still:
            return "improving"
        return p.status if untouched else "active"

    whens, seen = (None, day(1), day(5)), set()
    for status in ("active", "improving", "resolved"):
        for slipped_at in whens:
            for clean_at in whens:
                for resolved_at in whens:
                    for after in (None, 1, 2):
                        row = PatternState(KEY, occurrences=2, status=status, clean_after=after,
                                           slipped_at=slipped_at, last_clean_at=clean_at,
                                           resolved_at=resolved_at)
                        assert standing(row) == before(row), row
                        seen.add(before(row))
    assert seen == {"active", "improving", "resolved"}


# ---- The course comes to somebody who is at B1 already -------------------------------------------

def since_b1(slip: float = 0) -> PatternState:
    """It slipped at A2 on day `slip`, then three clean calls at B1 without the course: the
    old count alone saw them."""
    states = slipped(slip)
    for d in (11, 12, 13):
        fold_patterns(states, {}, {KEY: 1}, session_id=uuid4(), at=day(d))
    return states[KEY]


def test_what_was_mastered_at_b1_before_the_course_stays_mastered():
    s = since_b1()
    # Without the day they came to B1, the evidence of A2 would say: it went wrong there.
    assert s.status == "resolved" and standing(s) == "active"
    assert old_mark(s, came=day(10)) and standing(s, came=day(10)) == "resolved"
    # It gets its looks, as every old mark does, and keeps it until it slips.
    rule = replace(OVER_DAYS, came=day(10))
    states = {KEY: s}
    fold_patterns(states, {}, {}, session_id=uuid4(), at=day(20), rule=rule, also={KEY: 1})
    assert standing(s, day(10)) == "resolved" and s.recheck_at == day(20 + 2 * 20)
    fold_patterns(states, slips(KEY), {}, session_id=uuid4(), at=day(30), rule=rule)
    assert standing(s, day(10)) == "active"


def test_what_went_wrong_since_the_course_takes_the_evidence():
    """`came` is before the slip: no mark of the old count is kept."""
    s = since_b1(slip=10.5)
    assert s.status == "resolved" and standing(s, came=day(10)) == "active"
    assert not old_mark(s, came=day(10))


# ---- The old count, beside it ------------------------------------------------------------------

def as_main(states: dict, wrong: dict, right: dict, *, session_id, at) -> dict:
    """`fold_patterns` of main fb613d0, word for word."""
    for key, examples in wrong.items():
        if not examples:
            continue
        s = states.get(key) or PatternState(key, first_seen_at=at)
        s.occurrences += len(examples)
        s.sessions_seen += 1
        s.examples = (s.examples + [
            {"said": e.said, "correct": e.correct, "session_id": str(session_id),
             "at": at.isoformat()} for e in examples
        ])[-MAX_EXAMPLES:]
        s.clean_sessions = 0
        s.status = "active"
        s.last_seen_at = at
        s.last_session_id = session_id
        s.changed = True
        states[key] = s
    for key, n in right.items():
        s = states.get(key)
        if s is None or n <= 0 or wrong.get(key):
            continue
        s.correct_uses += n
        s.clean_sessions += 1
        s.status = "resolved" if s.clean_sessions >= 3 else "improving"
        s.changed = True
    return states


OLD = ("key", "occurrences", "sessions_seen", "correct_uses", "clean_sessions", "status",
       "examples", "first_seen_at", "last_seen_at", "last_session_id")


def old_columns(s: PatternState) -> tuple:
    return tuple(getattr(s, name) for name in OLD)


@pytest.mark.parametrize("rule", [OVER_DAYS, None])
def test_the_old_count_is_what_main_would_have_written(rule):
    """An app from before, the levels without the course and the tutor's own list go by
    it: whatever is only watched must not move it."""
    keys = [KEY, "gender.noun", "plural.noun"]
    rng = random.Random(7)
    for _ in range(300):
        mine, mains, at = {}, {}, T0
        for _ in range(12):
            at += timedelta(hours=rng.choice([1, 5, 30, 90]))
            wrong = slips(rng.choice(keys)) if rng.random() < 0.3 else {}
            right = {k: rng.randint(1, 3) for k in rng.sample(keys, rng.randint(0, 2))}
            also = {k: rng.randint(1, 3) for k in rng.sample(keys, rng.randint(0, 3))}
            sid = uuid4()
            as_main(mains, wrong, right, session_id=sid, at=at)
            fold_patterns(mine, wrong, right, session_id=sid, at=at, rule=rule, also=also)
            assert {k: old_columns(s) for k, s in mine.items()} == \
                {k: old_columns(s) for k, s in mains.items()}


def test_when_the_old_count_changed_is_kept_apart():
    """`updated_at` moves with every write; an app from before asks when the
    third clean conversation was."""
    s = before()
    talks(20, states={KEY: s})
    assert s.counted_at == day(-12)
    states = slipped(0)
    fold_patterns(states, {}, {KEY: 1}, session_id=uuid4(), at=day(1), rule=OVER_DAYS)
    talks(5, states=states)
    assert states[KEY].counted_at == day(1)


def test_a_slip_the_backend_of_before_folded_ends_the_evidence():
    """Both run on one database around a release, and after going back."""
    for at in (talks(1, 4), talks(1, 4, 8)):
        states = as_main({KEY: at}, slips(KEY), {}, session_id=uuid4(), at=day(9))
        s = states[KEY]
        assert not holds(s) and not mastered(s) and standing(s) == "active"
        # Three talks of one evening are one day again.
        s = talks(10, 10.01, 10.02, states=states)
        assert (standing(s), s.clean_days, s.clean_uses) == ("improving", 1, 6)


def test_at_b1_without_the_course_nothing_but_the_old_count_is_kept():
    states = fold_patterns({}, slips(KEY), {}, session_id=uuid4(), at=T0)
    for d in (1, 1.1, 1.2):
        fold_patterns(states, {}, {KEY: 1}, session_id=uuid4(), at=day(d))
    s = states[KEY]
    assert (s.status, s.recheck_at, s.last_clean_at, s.slipped_at) == (
        "resolved", None, None, None)
    # Whoever goes on at A2 keeps what they had mastered.
    assert standing(s) == "resolved"


# ---- What the analyzer checks --------------------------------------------------------------

KEYS = ["word_order.verb_second", "case.accusative", "gender.noun", "plural.noun",
        "conjugation.ending", "preposition.choice", "case.dative_preposition",
        "separable.prefix"]


def many(status: str, keys: list[str]) -> list[PatternMemory]:
    return [PatternMemory(k, 5 - i % 3, 2, status, (Example("a", "b"),), day(-i))
            for i, k in enumerate(keys)]


def test_the_prompts_list_stays_short_while_every_pattern_is_watched():
    mia, repo = uuid4(), InMemoryMemories()
    repo.patterns[mia] = {p.key: p for p in many("active", KEYS[:5]) + many(
        "improving", KEYS[5:])}
    memory = asyncio.run(repo.load(mia))
    assert len(memory.patterns) == MAX_ACTIVE and len(memory.improving) == MAX_IMPROVING
    assert set(memory.watched) == set(KEYS)


def test_the_prompts_list_goes_by_the_old_count():
    """The tutor's few patterns are the ones main would have named: evidence of
    the others doesn't move them up or out."""
    mia, repo = uuid4(), InMemoryMemories()
    repo.patterns[mia] = {KEY: talks(1, 4, 8)}  # mastered, but never asked about
    memory = asyncio.run(repo.load(mia))
    assert [p.key for p in memory.patterns] == [KEY] and memory.improving == ()
    # Three clean talks by the old count: out of the list, and still watched.
    s = talks(1)
    s.status, s.clean_sessions = "resolved", 3
    repo.patterns[mia] = {KEY: s}
    memory = asyncio.run(repo.load(mia))
    assert memory.patterns == memory.improving == () and memory.watched == (KEY,)


def memory_of(level: CefrLevel) -> tuple[FakeTextModel, LearnerMemory]:
    return FakeTextModel().reply(result()), snapshot(
        many("active", KEYS[:5]) + many("improving", KEYS[5:]), [],
        word_count=0, sessions=3, seconds=60, now=T0, watched=KEYS)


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
        word_count=0, sessions=3, seconds=60, now=T0, watched=KEYS)
    repo = InMemoryMemories()
    b, *_ = brain(model, memory=memory, repo=repo)
    play(b, *LESSON)
    [rows] = repo.findings.values()
    shown = {p.key for p in (*memory.patterns, *memory.improving)}
    assert {f.pattern_key for f in rows if f.kind == "correct_use"} == shown
    [exchange] = [f for f in rows if f.kind == "exchange"]
    assert set(exchange.payload["right"]) == set(KEYS) - shown
    # The old count goes by the rows alone, the evidence by both.
    assert tally(rows)[1] == dict.fromkeys(shown, 1)
    assert watched_uses(rows) == dict.fromkeys(set(KEYS) - shown, 1)


def test_what_slipped_today_is_asked_about_as_before():
    """Main asked for a correct use of today's slips, too (a slip the review
    takes back leaves them): a row of its own, though it is watched."""
    model = FakeTextModel().reply(result(right=[KEY]))
    repo = InMemoryMemories()
    b, *_ = brain(model, memory=replace(LearnerMemory(), watched=(KEY,)), repo=repo)
    b.today.slip(KEY, Example("ein Hund", "einen Hund"))
    play(b, *LESSON)
    [rows] = repo.findings.values()
    assert [f.pattern_key for f in rows if f.kind == "correct_use"] == [KEY]
    assert watched_uses(rows) == {}


def test_an_exchange_from_before_has_no_list():
    rows = [StoredFinding(1, 1, 0, "exchange", None, {"seqs": [1]}, None),
            StoredFinding(2, 1, 0, "correct_use", KEY, {}, None)]
    assert tally(rows)[1] == {KEY: 1} and watched_uses(rows) == {}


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


@pytest.mark.parametrize("level", [CefrLevel.A2, CefrLevel.B1])
def test_the_review_folds_by_the_level_of_the_conversation(level):
    now = datetime.now(UTC)
    row = PatternState(KEY, occurrences=1, sessions_seen=1, correct_uses=2, clean_sessions=2,
                       status="improving", last_seen_at=now - timedelta(days=3))
    repo = reviewed(level, {KEY: row}, now)
    s = repo.patterns[repo.mia.id][KEY]
    # (The live analyzer missed it: the review looks at A2 for every pattern of
    # theirs. This one is only watched, so the old count stays where it was.)
    assert (s.status, s.clean_sessions, s.clean_uses) == (
        ("improving", 2, 2) if level == CefrLevel.A2 else ("resolved", 3, 0))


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
    # Mastered before that was kept: four weeks after it last changed.
    old = PatternState("plural.noun", 1, 1, status="resolved")
    for weeks, due in ((3, False), (5, True)):
        repo.patterns[mia.id] = {"plural.noun": replace(
            old, updated_at=now - timedelta(weeks=weeks))}
        assert bool(asyncio.run(repo.watched(mia.id))) is due
