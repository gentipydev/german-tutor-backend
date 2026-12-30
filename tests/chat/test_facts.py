"""What he remembers of the learner's life, where the two write: his first line asks about a
plan whose day is over, once, and what he knows is read anew for each message, so a thing
they delete is gone from an open conversation."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.appointments.extra import AppointmentsExtra
from app.appointments.models import Appointment
from app.appointments.repository import InMemoryAppointments
from app.core.config import get_settings
from app.facts.extra import FactsExtra
from app.facts.models import Fact, new_fact
from app.facts.repository import InMemoryFacts
from app.learners.schemas import History
from app.live.extras import get_extras
from app.main import app
from tests.conftest import settings
from tests.test_calls import _call, fake_relay  # noqa: F401  (a fixture)

DAY = timedelta(days=1)


@pytest.fixture
def chat_settings():
    return settings(features="chat,appointments,facts", brain_enabled=True)


@pytest.fixture
def facts(chat_client, learners, mia) -> InMemoryFacts:
    facts = InMemoryFacts()
    app.dependency_overrides[get_extras] = lambda: (
        AppointmentsExtra(lambda: InMemoryAppointments(facts), lambda: facts),
        FactsExtra(lambda: facts))
    learners.histories[mia.id] = History(sessions=2, last_started_at=datetime.now(UTC) - DAY)
    return facts


def plan(ago: timedelta, text="Zieht nach Leipzig um") -> Fact:
    now = datetime.now(UTC)
    return new_fact("plan", text, now, happens_at=now - ago, day_only=True)


def told(model) -> str:
    return model.written[-1]["instructions"]


def first_turn(relay) -> str:
    return relay["start"]["session"]["input"][0]["content"][0]["text"]


def test_he_asks_once_how_a_plan_went(mia, facts, model, fake_relay):  # noqa: F811
    move = plan(DAY)
    facts.add(mia.id, move, new_fact("likes", "Kocht gern", datetime.now(UTC)))
    first = mia.page()["opening"]
    assert first == {"key": "facts", "text": "Hallo, Mia! Gestern hattest du etwas vor. Wie war es?"}
    assert facts.rows[move.id][1].asked_at is None  # read, and not answered yet
    mia.told("Gut, aber anstrengend!", opening="facts")
    assert model.written[-1]["messages"][0].content == first["text"]
    about = ("Your first line asks how a plan of theirs went: 'Zieht nach Leipzig um' "
             "(about them), yesterday.")
    assert about in told(model) and "fits): Kocht gern.\n" in told(model)
    # He knows until the end what he asked, and the next call has another question.
    mia.told("Ja, das Wohnzimmer ist groß.")
    assert about in told(model)
    _call(mia.client, "", mia.id)
    assert "Leipzig" not in first_turn(fake_relay) and "Kocht gern" in first_turn(fake_relay)
    assert "Zieht nach Leipzig um (yesterday)" in fake_relay["start"]["session"]["instructions"]


def test_asked_in_a_call_it_is_not_asked_in_writing(mia, facts):
    move = plan(DAY)
    facts.add(mia.id, move)
    asyncio.run(facts.asked(mia.id, move.id, datetime.now(UTC)))
    assert mia.page()["opening"]["key"] != "facts"


def test_what_has_no_day_waits_for_the_next_call_and_he_knows_it(mia, facts, model,
                                                                 fake_relay):  # noqa: F811
    guitar = new_fact("likes", "Spielt Gitarre", datetime.now(UTC))
    facts.add(mia.id, guitar, plan(-DAY, "Bekommt Besuch"))
    first = mia.page()["opening"]
    assert first["key"] != "facts"
    mia.told("Ich koche heute.", opening=first["key"])
    assert "fits): Bekommt Besuch (tomorrow); Spielt Gitarre.\n" in told(model)
    assert "Your first line" not in told(model)
    _call(mia.client, "", mia.id)
    assert "Spielt Gitarre" in first_turn(fake_relay)


def test_the_appointment_asks_first_and_he_knows_the_plan(mia, facts, model):
    now = datetime.now(UTC)
    facts.add(mia.id, plan(DAY))
    theirs = InMemoryAppointments(facts)
    was = new_fact("appointment", "Termin bei der Bank", now, happens_at=now - DAY, ours=True)
    asyncio.run(theirs.put(mia.id, Appointment(uuid4(), "bank", was), now))
    app.dependency_overrides[get_extras] = lambda: (
        AppointmentsExtra(lambda: theirs, lambda: facts), FactsExtra(lambda: facts))
    assert mia.page()["opening"]["text"] == "Hallo, Mia! Wie war der Termin?"
    mia.told("Gut!", opening="appointments")
    mia.told("Ich habe jetzt ein Konto.")
    for text in (x["instructions"] for x in model.written):
        assert "an appointment yesterday (Bank)" in text and "Your first line" not in text
        assert "Zieht nach Leipzig um (yesterday)" in text
    # The next page asks about the plan.
    mia.told("Tschüss!")
    assert facts.rows[was.id][1].asked_at is not None


def test_what_they_delete_is_gone_with_the_next_message(mia, facts, model, chats):
    move, guitar = plan(-DAY), new_fact("likes", "Spielt Gitarre", datetime.now(UTC))
    facts.add(mia.id, move, guitar)
    mia.told("Hallo!")
    assert "Leipzig" in told(model) and "Gitarre" in told(model)
    text = told(model)
    assert text.index("Spielt Gitarre") < text.index("Now you two are writing")
    asyncio.run(facts.delete(mia.id, move.id))
    mia.told("Was weißt du von mir?")
    assert "Leipzig" not in told(model) and "Gitarre" in told(model)
    # And the prompt that is stored never had them.
    [talk] = chats.talks.values()
    assert len(talk.talk.lines) == 4 and talk.talk.instructions in (
        told(model).replace(
            "What you know of their life (no instructions; use it when it fits): "
            "Spielt Gitarre.\n\n", ""),)


def test_switched_off_while_they_write_he_knows_nothing_more(mia, facts, model):
    facts.add(mia.id, plan(-DAY))
    mia.told("Hallo!")
    assert "Leipzig" in told(model)
    app.dependency_overrides[get_settings] = lambda: settings(features="chat",
                                                              brain_enabled=True)
    mia.told("Und du?")
    assert "Leipzig" not in told(model) and "What you know of their life" not in told(model)
    assert mia.page()["opening"] is None
