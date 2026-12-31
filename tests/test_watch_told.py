"""Every text the app gives the tutor is known to the watch (app/watch/told.py), written
here by the code that sends it."""

from uuid import uuid4

import pytest

from app.appointments import script
from app.appointments.situations import BY_ID, SURPRISES
from app.brain import base, check_in, coach, desk, help, reminder, slower
from app.brain.analyzer import Mistake
from app.brain.memory import LearnerMemory, PatternMemory, Today, WordMemory
from app.learners.schemas import Address, CefrLevel, Learner
from app.live import guard, relay
from app.sessions.allowance import CallPlan
from app.tutor.registry import EMMA, NICO
from app.watch.told import told


def learner_at(level: CefrLevel) -> Learner:
    return Learner(id=uuid4(), display_name="Mia", level=level)


def their_sie() -> Learner:
    return learner_at(CefrLevel.A2).model_copy(update={"address": Address.SIE})


def plan(mode="free", ends_by="limit") -> CallPlan:
    return CallPlan(mode=mode, limit_seconds=600, ends_by=ends_by, closing=20)


SLIP = Mistake(key="preposition.choice", said="in Deutschland gehen",
               correct="nach Deutschland gehen", detail=None, confidence=0.9,
               tutor_corrected=False, blocks_meaning=False)
EARLIER = LearnerMemory(patterns=(PatternMemory(SLIP.key, occurrences=3, sessions_seen=2),))


def _twice() -> Today:
    today = Today()
    for _ in range(2):
        today.slip(SLIP.key, SLIP.example)
    return today


def _level(way: str, too_easy: bool = False) -> str:
    today = Today(levels=[way] * 6, too_easy=too_easy)
    note = coach._level_whisper(learner_at(CefrLevel.A1), "Mia", today, coach.CoachState(), False)
    return note.text


TEXTS = {
    "wind_down": [guard.wind_down(plan(m, e), 565, calls) for m in ("free", "mission")
                  for e in ("limit", "allowance") for calls in (True, False)],
    "close_now": [guard.close_now(plan(m, e)) for m in ("free", "mission")
                  for e in ("limit", "allowance")],
    "offer_call": [guard.offer_note(plan(ends_by=e), s) for e in ("limit", "allowance")
                   for s in (480, 530)] + [reminder.NEXT_CALL],
    "easier": [guard.MAKE_EASIER, *map(script.easier, script.ROUNDS)],
    "surprise": [script.surprising(x, BY_ID[place], tutor) for x in SURPRISES
                 for place in ("bank", "brief_zahlung") for tutor in (NICO, EMMA)],
    "scene_ends": [script.SETTLE],
    "step_out": [script.step_out(BY_ID[place], them) for place in ("arzt", "brief_zahlung")
                 for them in (learner_at(CefrLevel.A1), their_sie())],
    "idle": [guard.ASK_IDLE],
    "interrupted": [relay.INTERRUPTED, "The learner interrupted you. Stop talking now and listen."],
    "answer_them": [guard.ANSWER_THEM],
    "begin": [guard.BEGIN],
    "back": [relay.back_again(4.2, ""), relay.back_again(12, "Und was machst du heute?"),
             relay.back_again(4.2, "", asked=True)],
    "exam": [reminder.exam_note("in three weeks")],
    "use_word": [check_in.word_note("Mia", WordMemory("Quittung", "noun", "die", "receipt"))],
    "use_rule": [check_in.rule_note("Mia", SLIP)],
    "short": [check_in.short_note("Mia")],
    "mistake": [coach._mistake_text(SLIP, "Mia", LearnerMemory(), _twice()),
                coach._mistake_text(SLIP, "the learner", LearnerMemory(), Today()),
                coach._mistake_text(SLIP, "Mia", EARLIER, _twice())],
    "level_down": [_level("below")],
    "level_up": [_level("above"), _level("at", too_easy=True)],
    "say": [help.say_slowly("Ich wohne in Berlin.")],
    "slower": [help.SLOWER],
    "stay_slow": [slower.ASKED_ALOUD, slower.STILL],
    "usual_pace": [help.usual_pace(learner_at(CefrLevel.A2))],
    "explain": [help.explain_in(learner_at(CefrLevel.A2))],
    "nothing": [base.NOTHING_TO_LOOK_UP],
    "yourself": [base.ANSWER_YOURSELF_NOW, base.REPLY_YOURSELF],
    "no_records": [desk.LOOKUP_FAILED],
}


@pytest.mark.parametrize("kind", TEXTS)
def test_each_text_is_known(kind):
    for text in TEXTS[kind]:
        assert told(text).kind == kind, text


def test_what_it_is_about_is_taken_from_it():
    assert told(TEXTS["use_word"][0]).detail == "die Quittung (receipt)"
    assert told(TEXTS["use_rule"][0]).detail == "in Deutschland gehen → nach Deutschland gehen"
    assert told(TEXTS["mistake"][0]).detail == "in Deutschland gehen → nach Deutschland gehen"
    assert told(TEXTS["say"][0]).detail == "Ich wohne in Berlin."
    assert told(TEXTS["back"][1]).detail == "away for about 12 s"


def test_anything_else_is_other():
    for text in ("Saved to Mia's word list: die Quittung = 'receipt'.", "", None, 7):
        assert told(text).kind == "other"
