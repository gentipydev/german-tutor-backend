"""The learner's appointments where the two write: his first line asks about the one that
is over, once, and he knows the next one."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.appointments.extra import AppointmentsExtra
from app.appointments.models import Appointment
from app.appointments.repository import InMemoryAppointments
from app.core.config import get_settings
from app.facts.models import new_fact
from app.live.extras import get_extras
from app.main import app
from tests.conftest import settings
from tests.test_calls import _call, fake_relay  # noqa: F401  (a fixture)

DAY = timedelta(days=1)


@pytest.fixture
def chat_settings():
    return settings(features="chat,appointments,facts", brain_enabled=True)


@pytest.fixture
def theirs(chat_client) -> InMemoryAppointments:
    repo = InMemoryAppointments()
    app.dependency_overrides[get_extras] = lambda: (
        AppointmentsExtra(lambda: repo, lambda: repo.facts),)
    return repo


def has(repo: InMemoryAppointments, who: UUID, ago: timedelta, where: str = "bank") -> Appointment:
    now = datetime.now(UTC)
    fact = new_fact("plan", "Termin", now, happens_at=now - ago, ours=True)
    a = Appointment(uuid4(), where, fact)
    asyncio.run(repo.put(who, a, now))
    return a


def asked_at(repo: InMemoryAppointments, a: Appointment) -> datetime | None:
    return repo.facts.rows[a.fact.id][1].asked_at


def test_his_first_line_asks_about_the_one_that_is_over(mia, theirs, model, fake_relay):  # noqa: F811
    a = has(theirs, mia.id, DAY)
    first = mia.page()["opening"]
    assert first == {"key": "appointments", "text": "Hallo, Mia! Wie war der Termin?"}
    # Read and not answered: he hasn't asked yet.
    assert asked_at(theirs, a) is None and mia.page()["opening"] == first
    mia.told("Es war gut, ich habe jetzt ein Konto.", opening=first["key"])
    [asked] = model.written
    assert [m.content for m in asked["messages"]][0] == first["text"]
    assert "They had an appointment yesterday (Bank)" in asked["instructions"]
    assert "your first line asks how it was" in asked["instructions"]
    assert "Don't ask why they were there" in asked["instructions"]
    assert asked_at(theirs, a) is not None
    _call(mia.client, "", mia.id)  # so the next call doesn't ask again
    first_turn = fake_relay["start"]["session"]["input"][0]["content"][0]["text"]
    assert "Wie war der Termin?" not in first_turn


def test_an_interview_has_its_own_question(mia, theirs):
    has(theirs, mia.id, DAY, "vorstellungsgespraech")
    assert mia.page()["opening"]["text"] == "Hallo, Mia! Wie war das Vorstellungsgespräch?"


def test_a_call_about_a_letter_has_its_own_question_and_its_kind_stays_out(mia, theirs, model):
    a = has(theirs, mia.id, DAY, "brief_zahlung")
    first = mia.page()["opening"]
    assert first == {"key": "appointments", "text": "Hallo, Mia! Wie war der Anruf?"}
    mia.told("Gut, ich habe alles gesagt.", opening=first["key"])
    text = model.written[0]["instructions"]
    assert "They wanted to phone an office yesterday" in text and "no pressure" in text
    for words in ("Zahlung", "payment", "an appointment", "a letter"):
        assert words not in text
    assert asked_at(theirs, a) is not None


def test_answered_with_another_first_line_it_is_still_to_be_asked(mia, theirs, model):
    """The page was read before the appointment was over."""
    a = has(theirs, mia.id, DAY)
    mia.told("Ich koche.", opening="middle1")
    assert "They had an appointment" not in model.written[0]["instructions"]
    assert asked_at(theirs, a) is None


def test_a_message_that_fails_has_answered_nothing(mia, theirs, model):
    a = has(theirs, mia.id, DAY)
    for _ in range(2):
        model.says(error=ConnectionError("gone"))
    assert "error" in mia.told("Gut!", opening="appointments")
    assert asked_at(theirs, a) is None


def test_he_knows_the_next_one(mia, theirs, model):
    has(theirs, mia.id, -DAY, "arzt")
    assert mia.page()["opening"]["key"] != "appointments"
    mia.told("Hallo!")
    text = model.written[0]["instructions"]
    assert "They have an appointment tomorrow at" in text and "(Arztpraxis, Doctor's)" in text
    assert text.index("They have an appointment") < text.index("Now you two are writing")
    # (He asked three times how the working day was, and "Morgen muss ich früh aufstehen"
    # didn't remind him of the appointment, 2026-12-30.)
    assert "Come to it once, where it fits, as when they speak of that day." in text
    assert "when they don't take it up" in text


def test_while_it_is_off_or_cannot_be_read_he_writes_as_ever(mia, theirs, model, monkeypatch,
                                                             chat_settings):
    a = has(theirs, mia.id, DAY)
    app.dependency_overrides[get_settings] = lambda: settings(features="chat", brain_enabled=True)
    assert mia.page()["opening"]["key"] != "appointments"
    app.dependency_overrides[get_settings] = lambda: chat_settings

    async def slow(*_):
        await asyncio.sleep(5)

    monkeypatch.setattr("app.chat.answers.LOAD_WITHIN", 0.01)
    monkeypatch.setattr(theirs, "of", slow)
    assert mia.page()["opening"]["key"] != "appointments"
    assert mia.told("Hallo!", opening="appointments")["done"]
    assert "appointment" not in model.written[0]["instructions"]
    assert asked_at(theirs, a) is None
