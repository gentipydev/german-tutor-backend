"""The tutor's reminders in a call (app/brain/reminder.py): only what he hasn't done,
at the right moment, at most as often as agreed, and never in a role play."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.memory import LearnerMemory
from app.brain.reminder import NEXT_CALL, Reminder, ReminderExtra, ReminderRules
from app.brain.repository import InMemoryMemories
from app.brain.session import LiveSessionBrain
from app.learners.schemas import CefrLevel, Exam, History, Learner
from app.live.call import CallSpec, Play
from app.live.extras import Moment
from app.tutor.registry import NICO
from tests.conftest import FakeTextModel, settings

NOW = datetime(2026, 12, 24, 9, tzinfo=UTC)
WITH_CALLS = CallSpec(can=frozenset({"call"}))


def mia(days: int | None = 40, **more) -> Learner:
    when = None if days is None else NOW.date() + timedelta(days=days)
    return Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2,
                   native_language="uk", exam=Exam.DTZ, target_date=when, **more)


def part(learner=None, history=None, call=CallSpec()) -> Reminder | None:
    return ReminderExtra().part(Moment(
        learner=learner or mia(), history=history or History(), memory=LearnerMemory(),
        call=call, tutor=NICO, now=NOW))


def talk(reminder: Reminder, *said: str, desk_busy: bool = False,
         call: CallSpec = CallSpec()) -> list[str]:
    """Plays a talk ("N: ..." is the tutor, "M: ..." the learner) through a real
    brain, a word at a time as GPT-Live sends it; the notes he got, each with the
    line at which it came."""
    async def go():
        got: list[str] = []
        brain = LiveSessionBrain(
            learner=mia(), history=History(), memory=LearnerMemory(), session_id=None,
            repo=InMemoryMemories(), model=FakeTextModel(), settings=settings(),
            parts=[reminder], call=call)
        line = ""

        async def send(event):
            assert event["type"] == "session.thinking.append"  # silent, never "speak now"
            assert event["delegation_id"] is None
            got.append(f"{line} -> {'exam' if 'exam' in event['content'] else 'call'}")
            return "nb_1"

        async def send_app(event): ...

        brain.attach(send, send_app, lambda text: None)
        if desk_busy:
            brain.desk._busy_until = brain.clock() + 60
        at = 0
        for line in said:
            who, text = line.split(": ", 1)
            kind = "output" if who == "N" else "input"
            for word in text.split():
                at += 200
                brain.observe(
                    f'{{"type":"session.{kind}_transcript.delta","start_ms":{at},'
                    f'"end_ms":{at + 200},"delta":" {word}"}}')
                await asyncio.sleep(0)
            await asyncio.sleep(0.01)
        await brain.detach()
        return got

    return asyncio.run(asyncio.wait_for(go(), 10))


CHAT = ("N: Hallo Mia! Wie geht es dir?", "M: Gut, danke.",
        "N: Was machst du heute?", "M: Ich arbeite bis vier Uhr.",
        "N: Und dann?", "M: Dann koche ich etwas.",
        "N: Was kochst du?", "M: Ich koche Suppe.",
        "N: Lecker! Mit Brot?", "M: Ja, mit Brot.",
        "N: Schön. Und morgen?", "M: Morgen habe ich frei.",
        "N: Super. Was machst du dann?", "M: Ich lese ein Buch.",
        "N: Welches Buch?", "M: Einen Krimi.",
        "N: Spannend!", "M: Ja, sehr.", "N: Und am Abend?", "M: Da schlafe ich.")


def test_he_is_reminded_of_the_exam_once_they_have_talked_a_little_and_once_more():
    assert talk(part(), *CHAT) == [
        "N: Lecker! Mit Brot? -> exam", "N: Spannend! -> exam"]


@pytest.mark.parametrize("said", [
    "N: Wie läuft es mit deiner Prüfung?", "M: Ich lerne für den DTZ.",
    "M: I have an exam soon."])
def test_not_if_one_of_them_has_brought_it_up(said):
    assert talk(part(), *CHAT[:4], said, *CHAT[4:]) == []


def test_not_again_once_he_has_done_it():
    after = ("N: Übrigens, wie läuft die Vorbereitung auf deine Prüfung?", "M: Ganz gut.")
    assert talk(part(), *CHAT[:10], *after, *CHAT[10:]) == ["N: Lecker! Mit Brot? -> exam"]


def test_he_is_reminded_of_the_next_call_as_they_begin_to_say_goodbye():
    heard = talk(part(mia(None), call=WITH_CALLS), *CHAT, "M: So, langsam muss ich los.",
                 "N: Alles klar!", "M: Bis bald!")
    assert heard == ["M: So, langsam muss ich los. -> call"]


def test_the_goodbye_is_too_late_for_the_exam():
    heard = talk(Reminder("in 6 weeks", True, ReminderRules(exam_after=9)), *CHAT[:12],
                 "M: Ich muss jetzt gehen.", "N: Schade.", "M: Ja.", "N: Bis dann!",
                 "M: Danke.", "N: Gern.", "M: Tschüss!", "N: Tschüss!")
    assert heard == ["M: Ich muss jetzt gehen. -> call"]


@pytest.mark.parametrize("said", [
    "N: Soll ich dich morgen wieder anrufen?", "N: Wann wollen wir wieder sprechen?",
    "N: Ich rufe dich morgen um sechs an."])
def test_not_if_he_has_offered_it_himself(said):
    assert talk(part(mia(None), call=WITH_CALLS), *CHAT, said, "M: Ja, gern.",
                "N: Schön.", "M: Ich muss los.") == []


@pytest.mark.parametrize("said, noted", [
    ("Ruf mich morgen um fünf an, ich muss jetzt gehen!", False),
    ("Kannst du mich morgen anrufen? Ich muss los.", False),
    ("Rufen Sie mich bitte am Montag an! Ich muss gehen.", False),
    ("Können Sie mich morgen anrufen? Ich muss los.", False),
    ("Meine Eltern rufen mich um acht an, ich muss los.", True),
    ("Meine Mutter ruft mich um acht an, ich muss los.", True),
])
def test_not_if_they_ask_for_a_call_themselves(said, noted):
    heard = talk(part(mia(None), call=WITH_CALLS), *CHAT, f"M: {said}")
    assert bool(heard) is noted
    # And where the wish comes after the goodbye, the note leaves room for it.
    assert "If they ask for a call themselves, set that one" in NEXT_CALL


def test_no_offer_after_two_sentences():
    assert talk(part(mia(None), call=WITH_CALLS), *CHAT[:4], "M: Ich muss los.") == []


def test_words_that_only_look_like_a_goodbye():
    for said in ("M: Ich muss um acht Uhr zur Arbeit.", "M: Ich gehe gern in den Park.",
                 "M: Morgen gehe ich einkaufen."):
        assert talk(part(mia(None), call=WITH_CALLS), *CHAT, said) == []


def test_nothing_while_he_looks_something_up():
    assert talk(part(), *CHAT, desk_busy=True) == []


def test_nothing_in_a_calls_last_moments():
    """The guard has told him to come to the end (app/live/guard.py)."""
    assert talk(part(), *CHAT, call=CallSpec(seconds=600)) != []
    assert talk(part(), *CHAT, call=CallSpec(seconds=40)) == []
    bye = (*CHAT, "M: So, langsam muss ich los.")
    assert talk(part(mia(None), call=WITH_CALLS), *bye, call=CallSpec(seconds=40)) == []


def test_who_gets_reminders():
    assert part(mia(None)) is None  # no exam, and an app that can't set a call
    assert part(mia(57)) is None and part(mia(-1)) is None
    assert part().exam == "in about 6 weeks" and not part().next_call
    assert part(call=WITH_CALLS).next_call
    quiet = History(offer_call=False)
    assert part(mia(None), quiet, WITH_CALLS) is None
    # The notes from last time are about it already: he waits until they bring it up.
    assert part(history=History(last_notes="Worried about the Prüfung.")) is None


def test_none_in_a_role_play():
    assert part(call=CallSpec("mission", can=frozenset({"call"}))) is None
    assert part(call=CallSpec("exam", play=Play("exam", "Ask part one.", "Hallo."))) is None


def test_a_note_never_says_now():
    assert ReminderExtra.name == "reminder"  # (in FEATURES, and in app/live/registered.py)
    assert "Before you say goodbye" in NEXT_CALL and "now" not in NEXT_CALL.lower().split()
