"""What a feature adds to a conversation (app/live/extras.py): each hook on its
own, through the route, and that none of them can stop a conversation."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.brain.repository import InMemoryMemories
from app.brain.review import review_session
from app.core.config import get_settings
from app.learners.schemas import CefrLevel, History, Learner
from app.live import relay as relay_module
from app.live.call import CallSpec, Play, asked_for
from app.live.extras import Extra, get_extras
from app.main import app
from app.tutor.persona import greeting_for, instructions_for
from tests.conftest import FakeTextModel, MemoryRecorder, RecordingBrain, settings
from tests.test_brain_review import TURNS, analysis, verdict
from tests.test_calls import _call, fake_relay  # noqa: F401  (a fixture)
from tests.test_live_delegation import STARTED, App, Live, SilentBrain, run
from tests.test_topic_call import authored

NOW = datetime(2026, 12, 23, 9, tzinfo=UTC)
ON = {"features": ["appointment", "exam", "broken"]}  # the stand-ins below
MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2, native_language="uk")
BACK = History(sessions=3, last_started_at=NOW - timedelta(days=2), last_notes="Her new job.")


class Appointment(Extra):
    """Stands in for a feature with records of its own."""

    name = "appointment"

    def __init__(self, found: object = "Bürgeramt") -> None:
        self.found, self.reviewed = found, []

    async def load(self, learner, item):
        if isinstance(self.found, Exception):
            raise self.found
        return self.found

    def section(self, m):
        return f"They had an appointment: {m.brought(self)}.\n" if m.brought(self) else ""

    def opening(self, m):
        return "Ask how the appointment went." if m.brought(self) else None

    def part(self, m):
        return Watching()

    async def after(self, session, result):
        self.reviewed.append((len(session.turns), result.summary))


class Watching:
    def attach(self, brain): self.brain = brain
    def heard(self, raw): ...
    def on_app(self, event): ...
    def analysed(self, a): return a


class Broken(Extra):
    """Fails wherever it can."""

    name = "broken"

    async def load(self, learner, item): raise RuntimeError("load")
    def play(self, m, item): raise RuntimeError("play")
    def section(self, m): raise RuntimeError("section")
    def opening(self, m): raise RuntimeError("opening")
    def part(self, m): raise RuntimeError("part")
    async def after(self, session, result): raise RuntimeError("after")


class Exam(Extra):
    """Stands in for a feature with a conversation of its own."""

    name = "exam"

    async def load(self, learner, item):
        return {"dtz.1": "Describe the photo."}.get(item)

    def play(self, m, item):
        task = m.brought(self)
        return task and Play("exam", f"You are the examiner. {task}\n", "Begin the exam.",
                             seconds=360, result=lambda turns, s: {"turns": len(turns)})


def with_it(extra: Appointment) -> CallSpec:
    return CallSpec(brought={extra.name: extra.found})


def test_its_lines_and_its_question():
    e = Appointment()
    text = instructions_for(MIA, BACK, NOW, call=with_it(e), extras=[Broken(), e])
    assert "They had an appointment: Bürgeramt." in text
    first = greeting_for(MIA, BACK, now=NOW, call=with_it(e), extras=[Broken(), e])
    assert first.endswith("Ask how the appointment went.")
    # Without its records it adds nothing at all.
    assert instructions_for(MIA, BACK, NOW, extras=[e]) == instructions_for(MIA, BACK, NOW)
    assert greeting_for(MIA, BACK, now=NOW, extras=[e]) == greeting_for(MIA, BACK, now=NOW)


def test_a_role_play_stays_a_role_play():
    e, unit = Appointment(), next(t for t in authored() if t.id == "baecker")
    call = CallSpec.of(unit, True, brought={e.name: e.found})
    assert instructions_for(MIA, BACK, NOW, call=call, extras=[e]) == instructions_for(
        MIA, BACK, NOW, topic=unit, mission=True)


def test_only_one_question_opens_a_conversation():
    first, second = Appointment(), Appointment()
    second.opening = lambda m: "Ask about the flat."
    said = greeting_for(MIA, BACK, now=NOW, call=with_it(first), extras=[first, second])
    assert "appointment" in said and "flat" not in said
    # The call they agreed on comes before every extra.
    agreed = History(sessions=3, last_started_at=NOW - timedelta(days=1), call_at=NOW,
                     call_question="Wie war das Kino?")
    said = greeting_for(MIA, agreed, now=NOW, call=with_it(first), extras=[first])
    assert "Kino" in said and "appointment" not in said


@pytest.mark.parametrize("extras", [[], [Appointment()], [Broken()], [Broken(), Appointment()],
                                    [Appointment(RuntimeError("the database is away"))]])
def test_the_route_brings_them_and_nothing_stops_it(client, fake_relay, extras):  # noqa: F811
    app.dependency_overrides[get_settings] = lambda: settings(**ON)
    app.dependency_overrides[get_extras] = lambda: extras
    _call(client, "?can=call,table")
    text = json.dumps(fake_relay["start"], ensure_ascii=False)
    works = any(isinstance(e, Appointment) and e.found == "Bürgeramt" for e in extras)
    assert ("They had an appointment: Bürgeramt." in text) == works
    brain = RecordingBrain.instances[-1].built_with
    assert brain["call"].can == {"table"}  # (no next call without the brain)
    assert len(brain["parts"]) == sum(isinstance(e, Appointment) for e in extras)


def test_a_conversation_with_a_script_of_its_own(client, fake_relay):  # noqa: F811
    app.dependency_overrides[get_settings] = lambda: settings(brain_enabled=True, **ON)
    app.dependency_overrides[get_extras] = lambda: [Broken(), Exam(), Appointment()]
    sent = _call(client, "?play=exam&item=dtz.1&can=call")
    session = fake_relay["start"]["session"]
    assert "You are the examiner. Describe the photo." in session["instructions"]
    # Nothing of the usual conversation: how he teaches, the extras, the next call.
    for usual in ("How to teach them:", "They had an appointment", "Next call:"):
        assert usual not in session["instructions"]
    assert session["input"][0]["content"][0]["text"].endswith("Begin the exam.")
    limits = next(e for e in sent if e["type"] == "call.limits")
    assert (limits["mode"], limits["topic"], limits["limit_seconds"]) == ("exam", None, 360)
    assert MemoryRecorder.instances[-1].result == {"turns": 0}


@pytest.mark.parametrize("query", ["?play=exam&item=unknown", "?play=nobody&item=1",
                                   "?play=broken&item=1", ""])
def test_a_play_that_isnt_there_is_a_usual_conversation(client, fake_relay, query):  # noqa: F811
    app.dependency_overrides[get_settings] = lambda: settings(**ON)
    app.dependency_overrides[get_extras] = lambda: [Broken(), Exam()]
    sent = _call(client, query)
    assert "How to teach them:" in fake_relay["start"]["session"]["instructions"]
    assert next(e for e in sent if e["type"] == "call.limits")["mode"] == "free"


def test_while_it_is_switched_off_nothing_of_it_is_there(client, fake_relay):  # noqa: F811
    app.dependency_overrides[get_extras] = lambda: [Exam(), Appointment()]
    _call(client, "?play=exam&item=dtz.1")
    text = json.dumps(fake_relay["start"], ensure_ascii=False)
    assert "How to teach them:" in text
    assert "examiner" not in text and "appointment" not in text
    assert RecordingBrain.instances[-1].built_with["parts"] == []


def test_what_the_app_can_do():
    assert asked_for("call, help,,") == {"call", "help"} and asked_for(None) == frozenset()


def test_the_app_reaches_the_brain_only_by_the_names_we_know(monkeypatch):
    monkeypatch.setattr(relay_module, "FOR_US", frozenset({"call.help"}))

    class Listening(SilentBrain):
        heard: list = []

        def on_app(self, event): self.heard.append(event)

    live, brain = Live([STARTED]), Listening()
    phone = App([{"type": "call.help", "want": "words"}, {"type": "call.other"}])
    run(live, phone, brain=brain, check=lambda: brain.heard)
    assert [e["type"] for e in brain.heard] == ["call.help"]
    assert all(not e["type"].startswith("call.") for e in live.got)  # none goes upstream


def test_after_the_review_each_by_itself():
    def reviewed(**on) -> list:
        repo, sid, e = InMemoryMemories(), uuid4(), Appointment()
        repo.add_session(sid, MIA, TURNS)
        model = FakeTextModel().reply(analysis()).reply(analysis()).reply(verdict())
        ended = asyncio.run(review_session(sid, repo=repo, model=model,
                                           settings=settings(**on), extras=[Broken(), e]))
        assert ended == "done" and repo.reviews[sid]["status"] == "done"
        return e.reviewed

    assert reviewed(**ON) == [(5, "Mia talked about pizza and books.")]
    assert reviewed() == []  # switched off


def test_a_shutdown_while_an_extra_works_leaves_the_review_done():
    class Slow(Appointment):
        async def after(self, session, result):
            self.reviewed.append("begun")
            await asyncio.sleep(60)

    async def stopped() -> str:
        repo, sid, e = InMemoryMemories(), uuid4(), Slow()
        repo.add_session(sid, MIA, TURNS)
        model = FakeTextModel().reply(analysis()).reply(analysis()).reply(verdict())
        work = asyncio.create_task(review_session(
            sid, repo=repo, model=model, settings=settings(**ON), extras=[e]))
        while not e.reviewed:
            await asyncio.sleep(0)
        work.cancel()
        with pytest.raises(asyncio.CancelledError):
            await work
        return repo.reviews[sid]["status"]

    assert asyncio.run(asyncio.wait_for(stopped(), 10)) == "done"
