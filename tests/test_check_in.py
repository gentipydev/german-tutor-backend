"""The check-in (app/brain/check_in.py): he is told of something from this talk the
learner hasn't used yet, and that he gets long; seldom, silently, and never twice."""

import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.brain.analyzer import Analysis, Mistake
from app.brain.base import thinking
from app.brain.check_in import CheckIn, CheckInExtra, CheckInRules
from app.brain.exchanges import Exchange
from app.brain.memory import LearnerMemory, PatternMemory, WordMemory
from app.brain.repository import InMemoryMemories
from app.brain.session import LiveSessionBrain
from app.learners.schemas import CefrLevel, History, Learner, Preferences
from app.live.call import CallSpec, Play
from app.live.extras import Moment
from app.tutor.registry import NICO
from tests.conftest import FakeTextModel, settings

MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2)
VERB2 = "word_order.verb_second"
EX = Exchange(1, (1,), "", "Ich wohne in Berlin.", "Schön.")
ROLL = WordMemory("Brötchen", "noun", "das", "bread roll")
RECEIPT = WordMemory("Quittung", "noun", "die", "receipt")
LONG = " ".join(["wort"] * 30) + "."


def slip(key: str = VERB2, confidence: float = 0.95) -> Mistake:
    return Mistake(key, "Dann ich gehe", "Dann gehe ich", None, confidence, True, False)


def one(*, words=(), mistakes=(), right=()) -> Analysis:
    return Analysis(EX, list(mistakes), list(right), list(words))


class Call:
    """A call of which only the analyses and the turns are played."""

    def __init__(self, learner: Learner = MIA, rules: CheckInRules = CheckInRules()) -> None:
        self.now, self.notes, self.at = 1000.0, [], 0
        self.part = CheckIn(learner, rules)
        self.brain = LiveSessionBrain(
            learner=learner, history=History(), memory=LearnerMemory(), session_id=None,
            repo=InMemoryMemories(), model=FakeTextModel(), settings=settings(),
            parts=[self.part], clock=lambda: self.now)

    async def exchange(self, a: Analysis = Analysis(EX), learner="Ich wohne in Berlin.",
                       tutor="Schön. Und du?", seconds=20.0) -> None:
        self.now += seconds
        for kind, text in (("input", learner), ("output", tutor)):
            self.at += 1000
            self.brain.observe(json.dumps({
                "type": f"session.{kind}_transcript.delta", "start_ms": self.at,
                "end_ms": self.at + 900, "delta": f" {text}"}))
        self.brain._apply(a)
        await asyncio.sleep(0)
        await asyncio.sleep(0)


def played(*exchanges, call: Call | None = None) -> list[tuple[int, str]]:
    """The notes he got, each with the number of the exchange after which it came. An
    exchange: an analysis, or (analysis, the learner's words, the tutor's)."""
    call = call or Call()

    async def go():
        async def send(event):
            assert event["type"] == "session.thinking.append" and event["delegation_id"] is None
            call.notes.append((n, event["content"]))
            return "nb_1"

        async def send_app(event): ...

        call.brain.attach(send, send_app, lambda text: None)
        n = 0
        for n, x in enumerate(exchanges, 1):
            await call.exchange(*(x if isinstance(x, tuple) else (x,)))
        await call.brain.detach()

    asyncio.run(asyncio.wait_for(go(), 10))
    return call.notes


NOTHING = Analysis(EX)


def test_after_four_exchanges_he_asks_for_a_word_from_the_talk():
    [(after, note)] = played(one(words=[ROLL]), NOTHING, NOTHING, NOTHING, NOTHING)
    assert after == 4
    assert note == (
        "Background note for you only; do not mention it. Earlier in this talk Mia met the word "
        "'das Brötchen (bread roll)' and hasn't used it yet. When your next thought is finished, "
        "ask one short question that they can answer with this word. Don't say it for them "
        "first; help if they don't find it.")


def test_not_a_word_they_have_said_themselves():
    for said in ("Ich kaufe zwei Brötchen.", "Das Brötchen, ja?"):
        assert played(one(words=[ROLL]), NOTHING, (NOTHING, said), NOTHING, NOTHING) == []


def test_nor_one_he_has_only_just_explained():
    assert [n for n, _ in played(NOTHING, NOTHING, NOTHING, one(words=[ROLL]), NOTHING, NOTHING,
                                 NOTHING)] == [6]


def test_a_rule_they_got_wrong_unless_they_have_got_it_right_since():
    [(after, note)] = played(one(mistakes=[slip()]), NOTHING, NOTHING, NOTHING)
    assert after == 4
    assert "Mia said 'Dann ich gehe' for 'Dann gehe ich'" in note and "Don't name the rule" in note
    assert played(one(mistakes=[slip()]), one(right=[VERB2]), NOTHING, NOTHING, NOTHING) == []
    assert played(one(mistakes=[slip(confidence=0.7)]), *[NOTHING] * 5) == []


def test_a_word_comes_before_a_rule_and_nothing_twice():
    notes = played(one(words=[ROLL], mistakes=[slip()]), *[NOTHING] * 15)
    assert [n for n, _ in notes] == [4, 8]
    assert "Brötchen" in notes[0][1] and "Dann ich gehe" in notes[1][1]


def test_at_most_three_in_a_call():
    words = [WordMemory(x, "noun", "das", "thing") for x in
             ("Fenster", "Regal", "Kissen", "Messer", "Handtuch")]
    assert len(played(one(words=words), *[NOTHING] * 30)) == 3


def test_no_rules_for_beginners_or_who_wants_light_corrections():
    light = MIA.model_copy(update={"preferences": Preferences(corrections="light")})
    beginner = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A0)
    for learner in (light, beginner):
        assert played(one(mistakes=[slip()]), *[NOTHING] * 5, call=Call(learner)) == []
        assert len(played(one(words=[ROLL]), *[NOTHING] * 5, call=Call(learner))) == 1


def test_never_within_a_minute_of_another_note_or_while_he_looks_something_up():
    call = Call()

    async def go():
        got = []

        async def send(event):
            got.append(event["content"])
            return "nb_1"

        async def send_app(event): ...

        call.brain.attach(send, send_app, lambda text: None)
        for a in (one(words=[ROLL]), NOTHING, NOTHING):
            await call.exchange(a)
        await call.brain.to_tutor(thinking(None, "The exam."))  # the reminder's
        for _ in range(2):  # 20 and 40 s later
            await call.exchange()
        assert got == ["The exam."]
        call.brain.desk._busy_until = call.now + 25
        await call.exchange()  # 60 s later, but the desk answers him
        assert got == ["The exam."]
        await call.exchange()
        assert len(got) == 2 and "Brötchen" in got[1]
        await call.brain.detach()

    asyncio.run(asyncio.wait_for(go(), 10))


def test_the_coach_keeps_its_distance_from_a_check_in():
    call = Call()
    call.brain.settings = settings(brain_whispers=True)
    call.brain.memory = LearnerMemory(patterns=(PatternMemory("gender.noun", 4, 3),))
    his = one(mistakes=[Mistake("gender.noun", "der Haus", "das Haus", None, 0.95, False, False)])
    notes = played(one(words=[ROLL]), NOTHING, NOTHING, his, his, his, his, call=call)
    assert [n for n, _ in notes] == [4, 7]  # the check-in; the coach a minute later
    assert "Brötchen" in notes[0][1] and "often gets this wrong" in notes[1][1]


def test_none_once_they_say_goodbye_or_the_next_call_is_set():
    bye = (NOTHING, "So, langsam muss ich los.")
    assert played(one(words=[ROLL]), NOTHING, NOTHING, bye) == []
    call = Call()
    call.brain.next_call = datetime(2026, 12, 25, 18, tzinfo=UTC)
    assert played(one(words=[ROLL]), *[NOTHING] * 5, call=call) == []


def test_none_in_a_calls_last_moments():
    """The guard has told him to come to the end (app/live/guard.py)."""
    def played_in(seconds: int | None) -> list:
        call = Call()
        call.brain.call = CallSpec(seconds=seconds)
        return played(one(words=[ROLL]), *[NOTHING] * 4, call=call)

    assert len(played_in(None)) == len(played_in(600)) == 1
    assert played_in(120) == []  # after the fourth answer 40 s are left


def test_he_is_told_when_he_gets_long():
    long = (NOTHING, "Ich wohne hier.", LONG)
    notes = played(NOTHING, long, long, NOTHING, NOTHING)
    assert [n for n, _ in notes] == [4]  # his second long turn is over
    assert "one short sentence and one open question are enough" in notes[0][1]
    assert played(NOTHING, long, NOTHING, NOTHING, NOTHING, NOTHING, long, NOTHING) == []


def test_a_long_answer_to_a_question_of_theirs_is_right():
    asked = (NOTHING, "Kannst du mir das erklären?", LONG)
    assert played(NOTHING, asked, asked, asked, NOTHING) == []


def test_told_so_twice_at_most():
    assert len(played(*[(NOTHING, "Ich wohne hier.", LONG)] * 40)) == 2


def test_none_in_a_role_play_or_an_exam():
    def part(call: CallSpec):
        return CheckInExtra().part(Moment(MIA, History(), LearnerMemory(), call, NICO,
                                          datetime.now(UTC)))

    assert isinstance(part(CallSpec()), CheckIn)
    assert part(CallSpec("mission")) is None
    assert part(CallSpec("exam", play=Play("exam", "Ask.", "Hallo."))) is None
