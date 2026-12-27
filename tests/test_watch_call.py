"""A whole watched call (app/watch/) through the real route, relay, brain and recorder's
place, with stand-ins for GPT-Live and the text model: what is taken down, what the page
gets, and that a watch in trouble never touches the call."""

import asyncio
import base64
import json
import logging
import threading
import time
from array import array
from math import pi, sin
from uuid import UUID, uuid4

import pytest
import websockets
from fastapi import WebSocketDisconnect

from app.brain.analyzer import ExchangeAnalysis, MistakeOut
from app.brain.base import FallbackBrain
from app.brain.llm import ModelFailed, Parsed, Usage
from app.brain.review import get_review_spawner, spawner
from app.brain.session import get_brain_factory
from app.core.config import get_settings
from app.main import app
from app.watch.calls import Troubles, WatchedCalls, get_watched_calls, replay
from app.watch.judge import Judge, SecondReading, Verdict, before_it
from app.watch.story import Story
from tests.conftest import MemoryRecorder, bearer, make_token, settings
from tests.test_watch_checks import Talk

KEY = "a key for the tests"
MIA = uuid4()


def tone(ms: int, loud: int = 6000) -> str:
    n = 24 * ms
    return base64.b64encode(array("h", (
        int(loud * sin(2 * pi * 220 * i / 24000)) for i in range(n))).tobytes()).decode()


SOUND, SILENCE = tone(100), base64.b64encode(bytes(4800)).decode()


class Gpt:
    """GPT-Live's end. It says each of `lines` when the learner has stopped, writes down what
    they said, and once hands something to the backend."""

    def __init__(self) -> None:
        self.heard = ["Ich habe heute gearbeitet. Danach ich habe gekocht.",
                      "Wie gut ist mein Deutsch?", "Danke, tschüss Emma!"]
        self.lines = ["Hallo Mia! Was machst du heute?",
                      "Schön! Danach habe ich gekocht. Was kochst du gern?",
                      "Ich schaue kurz nach. Du sprichst schon gut.", "Tschüss, Mia!"]
        self.got: list[dict] = []

    async def __call__(self, ws) -> None:
        async def out(**event) -> None:
            await ws.send(json.dumps(event))

        async def speak() -> None:
            while True:
                if said:
                    text = said.pop(0)
                    for word in text.split():
                        await out(type="session.output_transcript.delta", delta=word + " ")
                    for _ in range(4):
                        await out(type="session.output_audio.delta", delta=SOUND)
                        await asyncio.sleep(0.1)
                await out(type="session.output_audio.delta", delta=SILENCE)
                await asyncio.sleep(0.1)

        self.got.append(json.loads(await ws.recv()))
        await out(type="session.started", session={"id": "live_1"})
        said = [self.lines[0]]
        speaking = asyncio.create_task(speak())
        turn = loud = quiet = 0
        try:
            async for raw in ws:
                e = json.loads(raw)
                if e["type"] == "session.close":
                    await out(type="session.usage.updated", usage={"seconds": 9},
                              context_window={"usage_ratio": 0.02})
                    await out(type="session.closed", reason="client_request")
                    return
                if e["type"] != "session.input_audio.append":
                    self.got.append(e)
                    if e["type"].endswith(".append"):
                        await out(type=e["type"] + "ed", client_event_id=e.get("event_id"))
                    if e.get("delegation_id"):
                        said.append(self.lines[2])
                    continue
                if any(base64.b64decode(e["audio"])):
                    loud, quiet = loud + 1, 0
                    continue
                quiet += 1
                if loud and quiet == 3:
                    loud = 0
                    for word in self.heard[turn].split():
                        await out(type="session.input_transcript.delta", delta=" " + word)
                    if turn == 1:
                        await out(type="session.delegation.created",
                                  delegation={"id": "d1", "target": "client"})
                    else:
                        said.append(self.lines[1 if turn == 0 else 3])
                    turn += 1
        finally:
            speaking.cancel()


class Reader:
    """The text model: finds the mistake, and an invention of the tutor's."""

    def __init__(self, holds: bool = True) -> None:
        self.asked: list[str] = []
        self.holds = holds  # what the second reading says of an objection
        self.objections: list[str] = []

    async def parse(self, schema, *, input: str, model: str, **_):
        self.asked.append(schema.__name__)
        usage = Usage(model, 1000, 0, 100)
        if schema is ExchangeAnalysis:
            wrong = [MistakeOut(said="Danach ich habe", correct="Danach habe ich",
                                pattern_key="word_order.verb_second", detail=None, confidence=0.95,
                                tutor_corrected=False, blocks_meaning=False)
                     ] if "Danach ich" in input else []
            return Parsed(ExchangeAnalysis(mistakes=wrong, got_right=[], words=[], level="at",
                                           asr_doubt=False), usage, 0.01)
        if schema is Verdict:
            last = input.split("JUDGE THIS")[1]
            return Parsed(Verdict.model_validate({"flaws": [
                {"kind": "untrue", "why": "It has no notes.", "sure": 0.9}
            ] if "schaue kurz" in last else []}), usage, 0.01)
        if schema is SecondReading:
            self.objections.append(input)
            return Parsed(SecondReading(why="She said so.", holds=self.holds), usage, 0.01)
        raise ModelFailed(f"no {schema.__name__} here")


@pytest.fixture
def gpt():
    """The stand-in on a port of its own, in a thread of its own."""
    live, loop = Gpt(), asyncio.new_event_loop()
    ready: list[int] = []

    over = loop.create_future()

    async def serve() -> None:
        async with websockets.serve(live, "127.0.0.1", 0) as server:
            ready.append(server.sockets[0].getsockname()[1])
            await over

    thread = threading.Thread(target=lambda: loop.run_until_complete(serve()), daemon=True)
    thread.start()
    while not ready:
        time.sleep(0.01)
    live.port = ready[0]
    yield live
    loop.call_soon_threadsafe(over.set_result, None)
    thread.join(5)
    loop.close()


@pytest.fixture
def watched(client, memories, gpt, tmp_path, monkeypatch):
    """A server that watches Mia's calls, with the real brain on stand-ins."""
    model, kept = Reader(), WatchedCalls()
    with_watch = settings(
        live_endpoint=f"ws://127.0.0.1:{gpt.port}/live", watch_key=KEY, watch_dir=str(tmp_path),
        admin_user_ids=[MIA], brain_enabled=True, brain_whispers=True, watch_judge=True,
        watch_name="the test")
    monkeypatch.setattr("app.brain.session.text_model_for", lambda s: model)
    monkeypatch.setattr("app.watch.calls.text_model_for", lambda s: model)
    app.dependency_overrides[get_settings] = lambda: with_watch
    app.dependency_overrides[get_watched_calls] = lambda: kept
    del app.dependency_overrides[get_brain_factory]
    app.dependency_overrides[get_review_spawner] = lambda: spawner(memories, model, with_watch)
    monkeypatch.setattr(MemoryRecorder, "session_id", uuid4())
    monkeypatch.setattr(Judge, "LATER", 0.0)
    kept.model, kept.settings, kept.folder = model, with_watch, tmp_path
    return kept


def call(client, who: UUID = MIA, turns: int = 3, first=(), after=lambda ws: None) -> list[dict]:
    """Mia's phone: speaks when Emma has finished, and hangs up in the end."""
    got: list[dict] = []
    with client.websocket_connect("/v1/live?tutor=emma&can=call,help&can_resume=1",
                                  headers={**bearer(make_token(who)),
                                           "user-agent": "Dart/3.13 (dart:io)"}) as ws:
        def listen() -> None:
            while True:
                try:
                    got.append(ws.receive_json())
                except (WebSocketDisconnect, KeyError, RuntimeError):
                    return

        listening = threading.Thread(target=listen, daemon=True)
        listening.start()
        for e in first:
            ws.send_json(e)

        def says(piece: str, seconds: float) -> None:
            for _ in range(int(seconds * 10)):
                ws.send_json({"type": "session.input_audio.append", "audio": piece})
                time.sleep(0.1)

        says(SILENCE, 1.3)
        for _ in range(turns):
            says(SOUND, 0.5)
            says(SILENCE, 1.6)
        after(ws)
        ws.send_json({"type": "session.close"})
        listening.join(5)
    return got


def ended(watched: WatchedCalls):
    r = watched.latest()
    until = time.monotonic() + 8
    while not r.closed.is_set() and time.monotonic() < until:
        time.sleep(0.05)
    if r.disk is not None:
        r.disk.wait()
    return r


def marks(story: Story) -> dict[str, list[str]]:
    return {c.id: [m["title"] for m in c.marks.values()] for c in story.checks if c.marks}


def test_a_whole_call_is_taken_down_and_judged(client, watched, gpt):
    got = call(client, first=[{"type": "call.log", "at": 900, "log": [
        {"at": 100, "k": "start", "tapped": 0, "heard": 900},
        {"at": 800, "k": "beat", "mouth": 5, "spoke": 900, "frames": 60, "late": 1}]}])
    r = ended(watched)
    story = r.story

    # The app is told that it is watched, before anything else.
    assert got[0] == {"type": "call.watch"}
    # Who said what: the same turns that the recorder counts.
    assert [(t.who, t.text) for t in story.turns] == [
        ("tutor", gpt.lines[0]), ("learner", gpt.heard[0]), ("tutor", gpt.lines[1]),
        ("learner", gpt.heard[1]), ("tutor", gpt.lines[2]), ("learner", gpt.heard[2]),
        ("tutor", gpt.lines[3])]
    # What the app did: the mistake was found, the lookup answered.
    did = {i["id"]: i for i in story.items_of("did")}
    assert did["did:found:1"]["title"] == (
        "Mistake: Danach ich habe → Danach habe ich")
    assert did["did:found:1"]["silent"]  # why no note about it went to the tutor
    assert "answered after" in did["did:look:d1"]["why"]
    assert story.lookups["d1"].intent == "progress"
    # Every check looked, none broke, and only what the model invented stands out.
    assert not [c.broken for c in story.checks if c.broken]
    assert marks(story) == {"opinion": ["This may not be true"]}
    states = {c.id: c.state for c in story.checks}
    for id in ("opens", "replies", "finish", "short", "mistakes", "lookups", "notes",
               "goodbye", "phone", "openai", "mic", "start", "mouth", "picture", "records",
               "checked", "models", "errors", "log", "pace"):
        # ("models" are the stand-in's: it reports nothing itself)
        assert states[id] == ("open" if id == "models" else "ok"), (id, states[id])
    assert story.state == "over" and story.reason == "client" and story.billed == 9
    # How it began and what it was told is there as well.
    assert story.about["tutor"] == "Emma" and story.about["app"] == "Dart/3.13 (dart:io)"
    assert story.prompt == gpt.got[0]["session"]["instructions"]


def test_an_objection_is_read_a_second_time(client, watched, gpt):
    """With all that was said before, what the app told the tutor, and what came after."""
    watched.model.holds = False
    call(client)
    story = ended(watched).story
    assert marks(story) == {}
    opinion = next(c for c in story.checks if c.id == "opinion")
    assert opinion.state == "ok" and not opinion.marks
    (read,) = watched.model.objections
    before, rest = read.split("THIS TURN\n")
    this, after = rest.split("AFTERWARDS\n")
    assert before.startswith(f"Emma: {gpt.lines[0]}\nLearner: {gpt.heard[0]}")
    assert "schaue kurz" in this
    assert "This may not be true: It has no notes." in after


def test_the_second_opinion_knows_what_the_app_told_the_tutor():
    """"About nine minutes" is no invention when a note said so."""
    talk = (Talk().emma("Hallo Mia!").send("[Private note] The call has lasted nine minutes.")
            .mia("Wie lange sprechen wir schon?").emma("Etwa neun Minuten."))
    story = talk.story
    assert before_it(story, story.turns[2]) == (
        "Emma: Hallo Mia!\n(The app told Emma: [Private note] The call has lasted nine minutes.)\n"
        "Learner: Wie lange sprechen wir schon?")
    # A long call: the last part of it, and that there was more.
    many = Talk()
    for _ in range(130):
        many.emma("Das ist ein langer Satz mit vielen Wörtern darin. " * 2).mia("Ja, das stimmt.")
    long = before_it(many.story, many.story.turns[-2])
    assert long.startswith("(The beginning is left out.)\n…") and len(long) < 14100
    assert long.endswith("Learner: Ja, das stimmt.")


def test_what_is_on_disk_tells_the_same_story(client, watched):
    call(client, turns=2)
    r = ended(watched)
    folder = watched.folder / r.id
    assert {p.name for p in folder.iterdir()} == {
        "events.jsonl", "call.json", "prompt.txt", "summary.txt", "tutor.pcm", "learner.pcm"}
    events, story = replay(folder)
    assert events == r.events
    assert {i["id"]: i for i in story.changes()} == {i["id"]: i for i in r.story.changes()}
    text = (folder / "summary.txt").read_text()
    assert "Learner: Wie gut ist mein Deutsch?" in text and "WHAT TO LOOK AT" in text
    assert watched.known(watched.settings)[0]["call"] == r.id


def test_only_those_who_may_be_watched_are(client, watched, gpt):
    got = call(client, who=uuid4(), turns=1)
    assert watched.latest() is None and "call.watch" not in [e["type"] for e in got]
    # And the page can say why there is nothing to see.
    assert watched.missed is not None
    # The call itself is what it always is.
    assert "session.started" in [e["type"] for e in got]


@pytest.mark.parametrize("broken", ["story", "ear", "disk", "begin"])
def test_a_watch_in_trouble_never_touches_the_call(client, watched, gpt, monkeypatch, broken,
                                                   tmp_path):
    def fails(*_, **__):
        raise RuntimeError("the watch is broken")

    if broken == "story":
        monkeypatch.setattr(Story, "add", fails)
    elif broken == "ear":
        monkeypatch.setattr("app.watch.ear.Voice.hear", fails)
    elif broken == "disk":
        (tmp_path / "file").write_text("no folder")
        object.__setattr__(watched.settings, "watch_dir", str(tmp_path / "file" / "deeper"))
    else:
        monkeypatch.setattr("app.watch.calls.Recording", fails)
    got = call(client, turns=2)
    kinds = [e["type"] for e in got]
    assert kinds.count("session.output_transcript.delta") > 8 and "error" not in kinds
    assert [e for e in gpt.got if e.get("delegation_id")]  # the lookup was answered
    if broken == "ear":
        assert "The log missed something (received)" in marks(ended(watched).story)["log"]
    if broken == "disk":
        assert "The log can no longer be written to disk" in marks(ended(watched).story)["log"]


def test_a_call_that_breaks_is_closed_and_says_why(client, watched, monkeypatch):
    async def relay(*_, **__):
        raise RuntimeError("no way to GPT-Live")

    monkeypatch.setattr("app.api.routes.live.relay", relay)
    troubles = Troubles(watched)
    logging.getLogger().addHandler(troubles)
    try:
        with client.websocket_connect("/v1/live", headers=bearer(make_token(MIA))) as ws:
            with pytest.raises(WebSocketDisconnect):
                while True:
                    ws.receive_json()
    finally:
        logging.getLogger().removeHandler(troubles)
    story = watched.latest().story
    assert story.state == "over" and story.reason == "error"
    assert "An error on the server" in marks(story)["errors"]
    assert any("no way to GPT-Live" in m["detail"] for m in story.items_of("mark"))


@pytest.mark.parametrize(("stopping", "why"), [(True, "cut"), (False, "closed")])
def test_a_call_that_nobody_hung_up_says_so(client, watched, stopping, why):
    with client.websocket_connect("/v1/live", headers=bearer(make_token(MIA))) as ws:
        while ws.receive_json()["type"] != "session.started":
            pass
        if stopping:
            watched.stop()  # a new version of the server takes over
        ws.close()
        assert ended(watched).story.reason == why


def test_a_route_that_never_says_how_it_ended_is_closed_as_well(client, watched, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("before the call began")

    monkeypatch.setattr("app.api.routes.live.session_start", broken)
    with pytest.raises(RuntimeError):
        with client.websocket_connect("/v1/live", headers=bearer(make_token(MIA))) as ws:
            ws.receive_json()
    r = watched.latest()
    assert not r.running and r.story.reason == "error"


def test_nothing_is_watched_without_a_key(client, watched, gpt):
    object.__setattr__(watched.settings, "watch_key", None)
    call(client, turns=1)
    assert watched.latest() is None and watched.missed is None
    assert client.get("/watch").status_code == 404


def test_the_fallback_brain_is_watched_too(client, watched):
    app.dependency_overrides[get_brain_factory] = lambda: lambda **_: FallbackBrain()
    call(client, turns=2)
    story = ended(watched).story
    assert story.lookups["d1"].answered is not None
    assert "lookups" in marks(story)  # "There is nothing to look up": to be looked at
