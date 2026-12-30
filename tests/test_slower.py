"""The learner asks aloud for slower German (app/brain/slower.py): the tutor is told to
stay slow until the end, silently, and only when it was really asked of him."""

import asyncio
import json
from uuid import uuid4

import pytest

from app.brain.memory import LearnerMemory
from app.brain.repository import InMemoryMemories
from app.brain.session import LiveSessionBrain
from app.brain.slower import ASKED_ALOUD, STILL, STILL_AFTER, SlowerPlease, asks_for_slower
from app.learners.schemas import CefrLevel, History, Learner
from app.live.call import CallSpec
from tests.conftest import FakeTextModel, settings


@pytest.mark.parametrize("said", [
    "Kannst du langsamer sprechen?", "Können Sie das bitte langsam sagen?", "Bitte langsamer!",
    "Entschuldigung, Moment bitte! Kannst du ein bisschen langsamer reden", "Langsamer, bitte.",
    "Sprich bitte langsam.", "Noch einmal langsam, bitte.", "Du sprichst zu schnell.",
    "Das war zu schnell für mich.", "Nicht so schnell, bitte!", "Langsam!",
    "Could you speak more slowly, please?", "Can you say that slower?", "You talk too fast."])
def test_what_asks_for_it(said):
    assert asks_for_slower(said)


@pytest.mark.parametrize("said", [
    "Ich spreche langsam.", "Ich lerne langsam, aber gern.", "Bitte nicht so langsam!",
    "Kannst du bitte nicht so langsam sprechen?", "Du sprichst zu langsam.",
    "Das Auto fährt zu schnell.", "Können Sie bitte langsamer fahren?", "Ich laufe nicht so schnell.",
    "Mein Computer ist langsam.", "Er isst langsamer als ich.", "Bitte, ich lerne langsam.", ""])
def test_what_does_not(said):
    assert not asks_for_slower(said)


def test_a_yes_to_his_offer_is_asking_too():
    assert asks_for_slower("Ja, bitte.", "Soll ich langsamer sprechen?")
    assert not asks_for_slower("Nein, danke.", "Soll ich langsamer sprechen?")
    assert not asks_for_slower("Ja, danke.", "Ich spreche jetzt langsamer. Ist das besser?")


def notes(*said: str, call: CallSpec = CallSpec(), busy: bool = False, apart: float = 1.0):
    """Plays a talk ("E: ..." the tutor, "M: ..." the learner) through a real brain, a word at
    a time; the notes he got, each with the line at which it came."""
    async def go():
        got, line, now = [], "", 0.0
        brain = LiveSessionBrain(
            learner=Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A1),
            history=History(), memory=LearnerMemory(), session_id=None, repo=InMemoryMemories(),
            model=FakeTextModel(), settings=settings(), call=call, clock=lambda: now)

        async def send(event):
            got.append((line, event["type"], event["content"]))
            return "nb_1"

        async def send_app(event): ...

        brain.attach(send, send_app, lambda text: None)
        for line in said:
            now += apart
            brain.desk._busy_until = now + 60 if busy and line != said[-1] else 0.0
            who, words = line.split(": ", 1)
            kind = "output" if who == "E" else "input"
            for word in words.split():
                brain.observe(json.dumps({"type": f"session.{kind}_transcript.delta",
                                          "delta": f" {word}"}))
                await asyncio.sleep(0)
        await asyncio.sleep(0.01)
        await brain.detach()
        return got

    return asyncio.run(go())


ASKS = "M: Kannst du langsamer sprechen?"


def test_he_is_told_once_and_silently():
    [(line, how, text)] = notes("E: Was machst du gern?", ASKS, "E: Ja, natürlich.", "M: Danke!",
                                "E: Was kochst du gern?")
    assert line == ASKS and how == "session.thinking.append" and text == ASKED_ALOUD
    assert "until the end" in text


def test_who_has_to_ask_again_is_heard_again():
    assert len(notes(ASKS, "E: Gern. Was kochst du heute?", ASKS, apart=40)) == 2
    many = [line for _ in range(6) for line in (ASKS, "E: Gern. Was kochst du heute?")]
    assert [text for _, _, text in notes(*many, apart=40)].count(ASKED_ALOUD) == 3


def test_he_is_reminded_after_a_while():
    """After three minutes she was as fast as before (2026-12-26)."""
    talk = [line for i in range(5) for line in ("E: Was kochst du?", "M: Suppe.")]
    got = notes(ASKS, *talk, apart=STILL_AFTER / 4)
    assert [text for _, _, text in got] == [ASKED_ALOUD, STILL, STILL]
    assert {how for _, how, _ in got} == {"session.thinking.append"}
    assert notes("M: Hallo!", *talk, apart=STILL_AFTER / 4) == []  # nobody has asked


def test_he_is_reminded_after_the_button_too():
    now, told = 0.0, []

    class Brain:
        call = CallSpec()
        clock = staticmethod(lambda: now)
        may_note = staticmethod(lambda gap: True)
        note_to_tutor = staticmethod(lambda text, what: told.append(text))

    part = SlowerPlease()
    part.attach(Brain())
    part.on_app({"type": "call.help", "want": "pace", "on": True})
    for now in (STILL_AFTER - 1, STILL_AFTER, 2 * STILL_AFTER - 1):
        part.heard('{"type":"session.output_audio.delta"}')
    assert told == [STILL]
    part.on_app({"type": "call.help", "want": "pace", "on": False})
    now = 9 * STILL_AFTER
    part.heard('{"type":"session.output_audio.delta"}')
    assert told == [STILL]


def test_it_waits_while_something_is_looked_up():
    [(line, _, _)] = notes(ASKS, "E: Moment, ich schaue kurz nach.", "E: Das war gut.", busy=True)
    assert line == "E: Das war gut."


def test_in_an_exam_nobody_slows_down():
    assert notes(ASKS, call=CallSpec("exam")) == []
    assert len(notes(ASKS, call=CallSpec("mission"))) == 1
