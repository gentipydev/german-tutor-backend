"""A tutor who remembers (app/facts/extra.py): what one conversation leaves, the next
one opens with, once."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.appointments.extra import AppointmentsExtra
from app.appointments.models import Appointment
from app.appointments.repository import InMemoryAppointments
from app.brain.repository import InMemoryMemories, ReviewResult, SessionForReview
from app.brain.review import review_session
from app.core.config import get_settings
from app.facts.asking import Asking
from app.facts.extra import SECTION_CHARS, FactsExtra, lines, to_ask
from app.facts.learn import FoundFacts
from app.facts.models import new_fact
from app.facts.repository import MOST_KEPT, InMemoryFacts
from app.learners.schemas import CefrLevel, History, Learner
from app.live.call import CallSpec
from app.live.extras import Moment, get_extras
from app.main import app
from app.tutor.persona import greeting_for, instructions_for
from tests.conftest import FakeTextModel, settings
from tests.facts.talks import TALKED, TALKS, fact, turns
from tests.test_brain_review import TURNS, analysis, verdict
from tests.test_calls import _call, fake_relay  # noqa: F401  (a fixture)

MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2, native_language="uk",
              timezone="Europe/Berlin")
RESULT = ReviewResult("Notes.", "Notes.")
DAY = timedelta(days=1)


class World:
    """The feature with stand-ins, at a time of its own."""

    def __init__(self, *known, now: datetime = TALKED, model: FakeTextModel | None = None):
        self.now, self.facts, self.model = now, InMemoryFacts(), model or FakeTextModel()
        self.facts.add(MIA.id, *known)
        self.extra = FactsExtra(lambda: self.facts, lambda _: self.model, settings,
                                lambda: self.now)

    def talk(self, *found, said=None, **more) -> None:
        self.model.reply(FoundFacts(facts=list(found)))
        asyncio.run(self.extra.after(
            SessionForReview(MIA, said or TALKS[0].turns, [], started_at=self.now, **more), RESULT))

    def call(self):
        """The next call: his instructions, his first turn, and what listens in it."""
        found = asyncio.run(self.extra.load(MIA, None))
        call = CallSpec(brought={"facts": found})
        back = History(sessions=2, last_started_at=self.now - DAY, last_notes="Practise colours.")
        # (In this order, as the server makes them: app/live/relay.py.)
        first = greeting_for(MIA, back, now=self.now, call=call, extras=[self.extra])
        told = instructions_for(MIA, back, self.now, call=call, extras=[self.extra])
        part = self.extra.part(Moment(MIA, back, None, call, MIA.tutor, self.now))
        return told, first, part

    def known(self) -> list[str]:
        return [f.text_de for f in asyncio.run(self.facts.of(MIA.id, self.now))]


class Tasks:
    def __init__(self): self.tasks = self
    def spawn(self, coro, name): asyncio.run(coro)


def they_talk(part: Asking, *his: str) -> None:
    part.attach(Tasks())
    for said in his or ("Hallo, Mia! Und, ", "wie war es", "?"):
        part.heard(json.dumps({"type": "session.output_transcript.delta", "delta": said},
                              separators=(",", ":")))
    part.heard('{"type":"session.input_transcript.delta","delta":"Ja"}')


@pytest.mark.parametrize("talk", TALKS, ids=lambda t: t.name)
def test_the_next_call_opens_with_the_right_question(talk):
    w = World()
    w.talk(*talk.found, said=talk.turns)
    w.now = talk.again
    _, first, part = w.call()
    assert talk.asks in first and "Practise colours" not in first
    they_talk(part)
    assert talk.asks not in w.call()[1]  # once, whatever they answered


def test_a_plan_is_asked_about_when_its_day_is_over():
    plan = new_fact("plan", "Zieht nach Leipzig um", TALKED, happens_at=TALKED + 2 * DAY)
    w = World(plan)
    told, first, part = w.call()
    assert "Zieht nach Leipzig um (on 26 December)" in told
    assert "Leipzig" not in first and part is None
    w.now = TALKED + 3 * DAY
    told, first, part = w.call()
    assert "Its day was yesterday" in first and "how it went" in first
    assert "Leipzig" not in told  # his question, and no second time in his instructions


def test_hanging_up_at_once_keeps_the_question():
    w = World(new_fact("likes", "Spielt Gitarre", TALKED))
    _, first, part = w.call()
    assert "Spielt Gitarre" in first
    part.attach(Tasks())
    part.heard('{"type":"session.output_transcript.delta","delta":"Hallo"}')
    assert "Spielt Gitarre" in w.call()[1]


def test_cutting_in_on_his_hello_keeps_the_question():
    w = World(new_fact("likes", "Spielt Gitarre", TALKED))
    they_talk(w.call()[2], "Hallo, ", "Mia!")
    _, first, part = w.call()
    assert "Spielt Gitarre" in first
    they_talk(part, "Hallo, Mia! Spielst du ", "noch Gitarre?", " Erzähl mal.")
    assert "Spielt Gitarre" not in w.call()[1]


def test_what_another_question_took_the_place_of_he_still_knows(client, learners,
                                                               fake_relay):  # noqa: F811
    """The appointment asks first: then the plan stands in what he knows."""
    now = datetime.now(UTC)
    facts = InMemoryFacts()
    facts.add(MIA.id, new_fact("plan", "Zieht nach Leipzig um", now, happens_at=now - DAY))
    theirs = InMemoryAppointments(facts)
    app.dependency_overrides[get_settings] = lambda: settings(
        features="appointments,facts", brain_enabled=True)
    app.dependency_overrides[get_extras] = lambda: (
        AppointmentsExtra(lambda: theirs, lambda: facts), FactsExtra(lambda: facts))
    learners.histories[MIA.id] = History(sessions=2, last_started_at=now - 2 * DAY)

    def told() -> tuple[str, str]:
        _call(client, "", MIA.id)
        s = fake_relay["start"]["session"]
        return s["input"][0]["content"][0]["text"], s["instructions"]

    first, text = told()
    assert "Zieht nach Leipzig um" in first and "Leipzig" not in text  # said once
    was = new_fact("appointment", "Termin bei der Bank", now, happens_at=now - DAY, ours=True)
    asyncio.run(theirs.put(MIA.id, Appointment(uuid4(), "bank", was), now))
    first, text = told()
    assert "Wie war der Termin?" in first and "Leipzig" not in first
    assert "Zieht nach Leipzig um (yesterday)" in text


def test_without_anything_he_is_the_tutor_he_was():
    w, back = World(), History(sessions=2, last_started_at=TALKED - DAY, last_notes="Colours.")
    told, _, part = w.call()
    without = replace(back, last_notes="Practise colours.")
    assert part is None and told == instructions_for(MIA, without, TALKED)


def test_an_appointment_of_theirs_stays_with_its_own_feature():
    theirs = new_fact("appointment", "Termin beim Arzt", TALKED, happens_at=TALKED - DAY,
                      ours=True)
    w = World(theirs)
    told, first, part = w.call()
    assert "Arzt" not in told + first and part is None
    w.talk(fact("likes", "Kocht gern", 1, replaces=1))
    assert "Arzt" not in w.model.calls[0]["input"]
    assert set(w.known()) == {"Termin beim Arzt", "Kocht gern"}


@pytest.mark.parametrize("more, kept", [
    ({}, True), ({"mode": "text", "written": True}, True), ({"mode": "mission"}, False),
    ({"mode": "exam"}, False), ({"rehearsal": "appointment"}, False),
])
def test_only_a_talk_tells_of_them(more, kept):
    w = World()
    w.talk(fact("likes", "Kocht gern", 1), **more)
    assert (w.known() == ["Kocht gern"]) is kept and bool(w.model.calls) is kept


def test_what_he_knows_stays_short_and_what_is_next_comes_first():
    facts = [new_fact("likes", f"Mag {n} {'sehr ' * 5}gern", TALKED) for n in range(9)]
    plan = new_fact("plan", "Fährt nach Italien", TALKED, happens_at=TALKED + DAY)
    text = lines([*facts, plan], MIA, TALKED)
    assert len(text) <= SECTION_CHARS and "): Fährt nach Italien (tomorrow); Mag 0" in text
    assert text.endswith(".\n") and lines([], MIA, TALKED) == ""
    short = [new_fact("likes", f"Mag {n}", TALKED) for n in range(9)]
    assert lines(short, MIA, TALKED).count("Mag") == 5


def test_a_plan_that_is_over_comes_before_what_is_new():
    old = new_fact("plan", "Zieht um", TALKED, happens_at=TALKED - 2 * DAY)
    last = new_fact("plan", "Hat eine Feier", TALKED, happens_at=TALKED - DAY)
    new = new_fact("likes", "Kocht gern", TALKED)
    assert to_ask([new, old, last], TALKED) is last
    assert to_ask([new, replace(last, asked_at=TALKED)], TALKED) is new
    assert to_ask([replace(new, asked_at=TALKED)], TALKED) is None


def test_he_remembers_thirty_things_at_most():
    w = World(*(new_fact("likes", f"Mag Nummer {n}", TALKED + timedelta(minutes=n))
                for n in range(MOST_KEPT)))
    w.now = TALKED + DAY
    w.talk(fact("likes", "Kocht gern", 1))
    assert len(w.known()) == MOST_KEPT
    assert "Kocht gern" in w.known() and "Mag Nummer 0" not in w.known()


@pytest.mark.parametrize("on, answers, kept", [
    (True, True, ["Kocht gern"]), (True, False, []), (False, True, []),
])
def test_it_comes_after_the_review_and_never_spoils_it(on, answers, kept):
    model = FakeTextModel().reply(analysis()).reply(analysis()).reply(verdict())
    if answers:
        model.reply(FoundFacts(facts=[fact("likes", "Kocht gern", 1)]))
    w, memories, session = World(model=model), InMemoryMemories(), uuid4()
    memories.add_session(session, MIA, TURNS, started_at=TALKED)
    ended = asyncio.run(review_session(
        session, repo=memories, model=model, extras=[w.extra],
        settings=settings(features=["facts"] if on else [])))
    assert (ended, memories.reviews[session]["status"], w.known()) == ("done", "done", kept)


def test_the_days_are_the_learners():
    late = datetime(2026, 12, 27, 23, 30, tzinfo=UTC)  # already Monday in Berlin
    plan = new_fact("plan", "Hat eine Feier", TALKED, happens_at=datetime(2026, 12, 27, 11,
                                                                          tzinfo=UTC))
    w = World(plan, now=late)
    assert "Its day was yesterday" in w.call()[1]
