"""A phone that loses its connection in the middle of a call comes back to the
same call (the audit of 2026-12-22, item 3). Over real sockets: the server as
it runs, a stand-in for GPT-Live, and phones whose connection is cut."""

import asyncio
import base64
import json
import time
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
import pytest
import uvicorn
import websockets
from fastapi import WebSocketDisconnect

from app.core.config import get_settings
from app.live import line as line_module
from app.live.guard import ASK_IDLE, CallGuard
from app.live.line import Line, Lines, get_lines
from app.main import app
from app.sessions.allowance import CallPlan
from tests.conftest import MemoryRecorder, bearer, make_token, settings


class Gpt:
    """GPT-Live's end: talks without a pause, silence too, as the real one does,
    says what it is told to say, and keeps what it gets."""

    def __init__(self) -> None:
        self.sessions = 0
        self.open = 0
        self.got: list[dict] = []
        self._says: asyncio.Queue[str] = asyncio.Queue()

    def say(self, text: str) -> None:
        self._says.put_nowait(text)

    async def __call__(self, ws) -> None:
        self.sessions += 1
        self.open += 1
        self.got.append(json.loads(await ws.recv()))
        await ws.send(json.dumps({"type": "session.started",
                                  "session": {"id": f"live_{self.sessions}"}}))
        talking = asyncio.create_task(self._talk(ws))
        try:
            async for raw in ws:
                event = json.loads(raw)
                self.got.append(event)
                if event["type"] == "session.close":
                    await ws.send(json.dumps({"type": "session.closed"}))
                    return
        finally:
            talking.cancel()
            self.open -= 1

    async def _talk(self, ws) -> None:
        while True:
            await ws.send(json.dumps({"type": "session.output_audio.delta", "delta": "AAAA"}))
            while not self._says.empty():
                await ws.send(json.dumps({"type": "session.output_transcript.delta",
                                          "delta": self._says.get_nowait()}))
            await asyncio.sleep(0.02)

    def silent(self) -> int:
        """How many pieces of silence he got: 0.1 s each, 16 bits at 24 kHz."""
        silence = base64.b64encode(bytes(4800)).decode()
        return sum(e.get("audio") == silence for e in self.got)

    def told(self) -> list[str]:
        """The instructions the tutor got during the call."""
        return [e["content"] for e in self.got if e["type"] == "session.instructions.append"]


class World:
    def __init__(self, port: int, gpt: Gpt, lines: Lines) -> None:
        self.url, self.gpt, self.lines = f"ws://127.0.0.1:{port}/v1/live", gpt, lines
        self.token = make_token()

    async def phone(self, query: str = "can_resume=1", token: str | None = None):
        return await websockets.connect(f"{self.url}?{query}", max_queue=None,
                                        additional_headers=bearer(token or self.token))


async def hang_up(*phones) -> None:
    """As the app does when the learner ends the call."""
    for phone in phones:
        await phone.send(json.dumps({"type": "session.close"}))
        await phone.close()


async def until(ws, kind: str, text: str = "") -> dict:
    """The next event of that kind (with that text) the phone gets."""
    async with asyncio.timeout(3):
        while True:
            event = json.loads(await ws.recv())
            if event["type"] == kind and text in str(event.get("delta", "")):
                return event


async def eventually(holds) -> None:
    async with asyncio.timeout(3):
        while not holds():
            await asyncio.sleep(0.01)


@pytest.fixture
def call(client):
    """Runs `scenario(world)` against the server on a port of its own."""

    def run(scenario, within: float = 5.0, **others) -> None:
        async def main() -> None:
            gpt, lines = Gpt(), Lines()
            async with websockets.serve(gpt, "127.0.0.1", 0) as live, _served() as port:
                there = live.sockets[0].getsockname()[1]
                app.dependency_overrides[get_settings] = lambda: settings(
                    live_endpoint=f"ws://127.0.0.1:{there}", resume_within_seconds=within,
                    **others)
                app.dependency_overrides[get_lines] = lambda: lines
                async with asyncio.timeout(15):
                    await scenario(World(port, gpt, lines))

        asyncio.run(main())

    return run


@asynccontextmanager
async def _served():
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, lifespan="off",
                                           log_level="error"))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    try:
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        await serving


def recorder() -> MemoryRecorder:
    return MemoryRecorder.instances[-1]


def test_a_call_goes_on_when_the_phone_comes_back(call):
    async def scenario(world: World) -> None:
        phone = await world.phone()
        line = await until(phone, "call.line")
        world.gpt.say("Hallo Mia! ")
        await until(phone, "session.output_transcript.delta", "Hallo")
        await asyncio.sleep(0.9)  # and it is heard
        phone.transport.abort()  # the Wi-Fi is gone
        world.gpt.say("Was machst du gern? ")
        await asyncio.sleep(0.4)

        phone = await world.phone(f"can_resume=1&resume={line['id']}&away=0.4")
        await until(phone, "session.output_audio.delta")
        await eventually(world.gpt.told)
        assert world.gpt.sessions == 1  # the same conversation: nothing began again
        silent = world.gpt.silent()
        assert 2 <= silent <= 8  # his input kept running for those 0.4 seconds
        await asyncio.sleep(0.3)
        assert world.gpt.silent() == silent
        [told] = world.gpt.told()
        assert "Was machst du gern?" in told and "Hallo Mia" not in told
        assert recorder().finished is None

        await phone.send(json.dumps({"type": "session.close"}))
        await eventually(lambda: recorder().finished)
        assert world.gpt.open == 0 and len(MemoryRecorder.instances) == 1
        said = "".join(recorder().events)
        assert "Hallo Mia" in said and "Was machst du gern?" in said  # one transcript

    call(scenario)


def test_the_phone_comes_back_before_the_server_has_noticed(call):
    """A connection that died without a word looks alive for a while: the new
    one takes its place at once."""
    async def scenario(world: World) -> None:
        first = await world.phone()
        line = await until(first, "call.line")
        await until(first, "session.started")
        second = await world.phone(f"can_resume=1&resume={line['id']}&away=4")
        await until(second, "session.output_audio.delta")
        await asyncio.wait_for(first.wait_closed(), 2)
        await second.send(json.dumps({"type": "session.input_audio.append", "audio": "BBBB"}))
        await eventually(lambda: any(e.get("audio") == "BBBB" for e in world.gpt.got))
        assert world.gpt.sessions == world.gpt.open == 1
        # Nothing was said meanwhile, so it is the learner who may have been unheard.
        assert "missed what they said" in world.gpt.told()[0]
        await hang_up(second)

    call(scenario)


def test_nobody_is_asked_whether_they_are_there_while_they_are_not(call):
    async def scenario(world: World) -> None:
        phone = await world.phone()
        line = await until(phone, "call.line")
        await until(phone, "session.started")
        phone.transport.abort()
        await asyncio.sleep(1.0)
        assert world.gpt.told() == []
        phone = await world.phone(f"can_resume=1&resume={line['id']}&away=1")
        await eventually(lambda: ASK_IDLE in world.gpt.told())
        await hang_up(phone)

    call(scenario, idle_ask_seconds=0.6)


def test_nobody_comes_back(call):
    async def scenario(world: World) -> None:
        phone = await world.phone()
        await until(phone, "session.started")
        phone.transport.abort()
        await asyncio.sleep(0.15)
        assert recorder().finished is None and world.gpt.open == 1
        await eventually(lambda: recorder().finished)
        assert recorder().finished == "client" and world.gpt.open == 0

    call(scenario, within=0.3)


@pytest.mark.parametrize("hangs_up, query", [
    (True, "can_resume=1"),  # the learner has ended it
    (False, ""),  # an app from before: closing is all it can say
])
def test_a_call_that_was_hung_up_ends_at_once(call, hangs_up, query):
    async def scenario(world: World) -> None:
        phone = await world.phone(query)
        await until(phone, "session.started")
        before = time.monotonic()
        await (hang_up(phone) if hangs_up else phone.close())
        await eventually(lambda: recorder().finished)
        assert time.monotonic() - before < 1

    call(scenario, within=10)


def test_an_app_from_before_hears_nothing_new(call):
    async def scenario(world: World) -> None:
        phone = await world.phone("")
        kinds = [json.loads(await phone.recv())["type"] for _ in range(4)]
        assert kinds[:2] == ["call.limits", "session.started"] and "call.line" not in kinds
        await phone.close()

    call(scenario)


def test_only_its_own_learner_can_come_back_to_a_call(call):
    async def scenario(world: World) -> None:
        phone = await world.phone()
        line = await until(phone, "call.line")
        for query, token in [("resume=unknown", world.token),
                             (f"resume={line['id']}", make_token())]:
            with pytest.raises(websockets.InvalidStatus) as e:
                await world.phone(query, token)
            assert e.value.response.status_code == 410
        await until(phone, "session.output_audio.delta")  # and it goes on
        await hang_up(phone)

    call(scenario)


def test_a_learner_has_one_call_at_a_time(call):
    """The newest counts: the other phone was put down, or has crashed."""
    async def scenario(world: World) -> None:
        first = await world.phone()
        await until(first, "session.started")
        second = await world.phone()
        await until(second, "session.started")
        await asyncio.wait_for(first.wait_closed(), 2)
        [one, two] = MemoryRecorder.instances
        assert one.finished == "client" and two.finished is None
        other = await world.phone(token=make_token())  # another learner's is untouched
        await until(other, "session.started")
        await until(second, "session.output_audio.delta")
        await hang_up(second, other)

    call(scenario)


def test_a_deleted_account_has_no_call(call, learners):
    """It ends on the other phone too, and nobody comes back to it."""
    async def scenario(world: World) -> None:
        phone = await world.phone()
        line = await until(phone, "call.line")
        await until(phone, "session.started")
        other = await world.phone(token=make_token())
        await until(other, "session.started")
        async with httpx.AsyncClient() as http:
            r = await http.delete(world.url.replace("ws:", "http:").replace("live", "me"),
                                  headers=bearer(world.token))
        assert r.status_code == 204
        await asyncio.wait_for(phone.wait_closed(), 2)
        await eventually(lambda: world.gpt.open == 1)
        for query in ("can_resume=1", f"can_resume=1&resume={line['id']}&away=1"):
            with pytest.raises(websockets.InvalidStatus):
                await world.phone(query)
        await until(other, "session.output_audio.delta")
        await hang_up(other)

    call(scenario)


# ---- The line itself ----------------------------------------------------------

class Phone:
    """A connection that takes what it is sent, or doesn't, and breaks after
    the things it `says`."""

    def __init__(self, stuck: bool = False, says: tuple[str, ...] = ()) -> None:
        self.stuck = stuck
        self.says = list(says)
        self.got: list[str] = []
        self.closed = False

    async def receive_text(self) -> str:
        if not self.says:
            await asyncio.Event().wait()
        said = self.says.pop(0)
        if said == "breaks":
            raise WebSocketDisconnect(1006)
        return said

    async def send_text(self, raw: str) -> None:
        if self.stuck:
            await asyncio.Event().wait()
        self.got.append(raw)

    async def close(self, code: int = 1000) -> None:
        self.closed = True


def test_a_phone_that_takes_nothing_has_gone():
    """Five seconds of his voice that never leave: better the next connection,
    which hears him as he speaks, than one that lags behind for good."""
    async def main() -> None:
        line, stuck, breaks = Line(within=1), Phone(stuck=True), []
        line.on_break = lambda: breaks.append(1)
        carrying = asyncio.create_task(line.carry(stuck))
        await asyncio.sleep(0)
        for i in range(60):
            await line.send_text(f"{i}")
            await asyncio.sleep(0)
        await asyncio.wait_for(carrying, 1)
        assert breaks == [1] and stuck.closed
        back = Phone()
        carrying = asyncio.create_task(line.carry(back, away=1.0))
        await asyncio.sleep(0)
        await line.send_text("now")
        await line.close()
        await asyncio.wait_for(carrying, 1)
        assert back.got == ["now"] and back.closed

    asyncio.run(main())


@pytest.mark.parametrize("within, alive", [(30, True), (0, False)])
def test_a_quiet_line_says_that_it_is_alive(monkeypatch, within, alive):
    """To an app that listens for it: others would only wonder."""
    monkeypatch.setattr(line_module, "_ALIVE_EVERY", 0.05)

    async def main() -> None:
        line, phone = Line(within=within), Phone()
        carrying = asyncio.create_task(line.carry(phone))
        await asyncio.sleep(0.25)
        assert set(phone.got) == ({'{"type": "call.alive"}'} if alive else set())
        assert len(phone.got) <= 5
        await line.close()
        await asyncio.wait_for(carrying, 1)

    asyncio.run(main())


def test_what_is_said_last_still_goes_out():
    async def main() -> None:
        line, phone = Line(), Phone()
        carrying = asyncio.create_task(line.carry(phone))
        await asyncio.sleep(0)
        for raw in ("call.end", "his last word"):
            await line.send_text(raw)
        await line.close()
        await asyncio.wait_for(carrying, 1)
        assert phone.got == ["call.end", "his last word"] and phone.closed

    asyncio.run(main())


def test_a_cancel_leaves_as_it_came():
    """Whoever stops the route knows their own cancel by its message (starlette's
    test client does); one that came while the connection was being closed had
    lost it, and a test failed now and then."""
    async def stopped(steps: int) -> tuple:
        line = Line(within=5)
        route = asyncio.create_task(line.carry(Phone(says=("breaks",))))
        for _ in range(steps):
            await asyncio.sleep(0)
        route.cancel("the server stops")
        try:
            await route
        except asyncio.CancelledError as e:
            return e.args
        return ("it was over",)

    async def main() -> None:
        ends = [await stopped(steps) for steps in range(1, 20)]
        assert ends[0] == ("the server stops",) and ends[-1] == ("it was over",)
        assert set(ends) == {ends[0], ends[-1]}, ends

    asyncio.run(main())


def test_nobody_waits_for_a_learner_who_has_hung_up():
    """Not even when GPT-Live is slow to close the call."""
    async def main() -> None:
        line = Line(within=60)
        close = json.dumps({"type": "session.close"})
        await line.carry(Phone(says=(close, "breaks")))
        assert await line.receive_text() == close
        with pytest.raises(WebSocketDisconnect):
            await asyncio.wait_for(line.receive_text(), 1)

    asyncio.run(main())


def test_the_learners_time_to_think_begins_again_when_they_are_back():
    now = [0.0]
    guard = CallGuard(CallPlan("free", 600, "limit", idle_ask=30, idle_end=75),
                      clock=lambda: now[0], tick=0)
    told: list[str] = []

    async def tell(event: dict) -> str:
        told.append(event["content"])
        return "nb_1"

    async def app(event: dict) -> None:
        pass

    async def main() -> None:
        running = asyncio.create_task(guard.run(tell, app))

        async def at(second: float) -> None:
            now[0] = second
            for _ in range(5):
                await asyncio.sleep(0)

        await at(20)
        guard.away()
        await at(48)  # nobody to ask
        assert told == [] and not running.done()
        guard.back()
        await at(77)
        assert told == []
        await at(79)
        assert told == [ASK_IDLE]
        running.cancel()

    asyncio.run(main())
