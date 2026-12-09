"""The relay against a stand-in for OpenAI on this machine, with the debug log
on and off."""

import asyncio
import base64
import json
import math
import wave
from array import array

import pytest
import websockets
from fastapi import WebSocketDisconnect

from app.live import debug_log
from app.live.relay import relay
from tests.conftest import settings

START = {
    "type": "session.start",
    "session": {"model": "gpt-live-1", "instructions": "Call them Mia."},
}


def pcm(seconds: float, amp: float) -> str:
    n = int(24000 * seconds)
    samples = array("h", (int(amp * 32767 * math.sin(i / 10)) for i in range(n)))
    return base64.b64encode(samples.tobytes()).decode()


QUIET, LOUD = pcm(0.1, 0.0), pcm(0.1, 0.3)
SENT = [
    {"type": "session.started", "session": {"id": "s1", "client_secret": "ek_hush",
                                            "audio": {"output": {"voice": "cedar"}}}},
    *[{"type": "session.output_audio.delta", "event_id": f"e{i}", "delta": d}
      for i, d in enumerate([QUIET, LOUD, LOUD] + [QUIET] * 7)],
    {"type": "session.output_transcript.delta", "delta": "Hallo", "start_ms": 0, "end_ms": 200},
    {"type": "session.output_transcript.delta", "delta": " Mia", "start_ms": 200, "end_ms": 400},
    {"type": "session.delegation.created", "delegation": {"id": "d1"}},
    {"type": "session.usage.updated", "usage": {"seconds": 2.0, "tokens": {"total_tokens": 7}}},
    {"type": "something.brand_new", "odd": [1, None, {"deep": True}]},
]


class App:
    """The app's end: says what it's given, then waits, then hangs up."""

    def __init__(self, says: list[str], frames: int) -> None:
        self.says = list(says)
        self.frames = frames
        self.got: list[str] = []
        self.heard = asyncio.Event()

    async def receive_text(self) -> str:
        if self.says:
            return self.says.pop(0)
        await self.heard.wait()
        raise WebSocketDisconnect(code=1001, reason="bye")

    async def send_text(self, raw: str) -> None:
        self.got.append(raw)
        if len(self.got) == self.frames:
            self.heard.set()


def run(log_path, says=(), sent=SENT, binary=True, audio=False):
    """Returns (how it ended, what the app got, what OpenAI got, observed)."""
    upstream_got: list[dict] = []
    observed: list[str] = []

    async def main():
        async def openai(ws):
            upstream_got.append(json.loads(await ws.recv()))
            if binary:
                await ws.send(b"\x01\x02")
            for e in sent:
                await ws.send(json.dumps(e))
            async for raw in ws:
                upstream_got.append(json.loads(raw))

        async with websockets.serve(openai, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            s = settings(
                live_endpoint=f"ws://127.0.0.1:{port}/live",
                live_debug_log=str(log_path) if log_path else "",
                live_debug_audio=audio,
            )
            app = App(list(says), len(sent))
            ended = await asyncio.wait_for(relay(app, s, START, observed.append), 10)
            await asyncio.sleep(0.05)
            return ended, app.got

    ended, got = asyncio.run(main())
    return ended, got, upstream_got, observed


MIC = json.dumps({"type": "session.input_audio.append", "audio": LOUD})
SAYS = [MIC, MIC, MIC, json.dumps({"type": "session.hack"}), "not json",
        json.dumps({"type": "session.input_audio.mute", "event_id": "evt_1"})]


def test_everything_is_written_down(tmp_path):
    path = tmp_path / "gpt.log"
    ended, *_ = run(path, SAYS)
    text = path.read_text()
    assert ended == "client"
    for expected in [
        "CONNECTED", "handshake response: 101", "websocket extensions",
        '"instructions": "Call them Mia."',
        "session.started", '"voice": "cedar"',
        '"delta": " Mia", "start_ms": 200',
        "something.brand_new", "[FIRST OF ITS KIND]",
        "BINARY 2 B, starts 0102",
        "session.hack", "[NOT FORWARDED]", "NOT JSON",
        "session.input_audio.mute",
        "US>OAI", '"event_id": "nb_1"', "There is nothing to look up for this",
        "APP DISCONNECTED code=1001 reason='bye'",
        "CLOSED ended by client",
        "SUMMARY after",
    ]:
        assert expected in text, expected


def test_the_inventory_lists_every_field_with_what_it_held(tmp_path):
    path = tmp_path / "gpt.log"
    run(path, SAYS)
    summary = path.read_text().split("SUMMARY after")[1]
    for expected in [
        "OAI>APP session.output_transcript.delta: 2 events",
        "end_ms: int, always, 2 distinct, 200 to 400; e.g. 200, 400",
        'usage.tokens.total_tokens: int, always, 1 distinct, 7 to 7; e.g. 7',
        "odd[]: int|null, 2x in 1 events",
        "odd[].deep: bool, always, 1 distinct; e.g. true",
        "APP>OAI session.input_audio.append: 3 events",
        "session.audio.output.voice: str, always",
    ]:
        assert expected in summary, expected


def test_audio_is_described_not_dumped(tmp_path):
    path = tmp_path / "gpt.log"
    run(path, SAYS)
    text = path.read_text()
    assert LOUD[:40] not in text and QUIET[:40] not in text
    assert "<pcm 4800 B = 100.0 ms, rms -13.5 dBFS, peak -10.5 dBFS>" in text
    assert "rms -inf dBFS" in text
    assert "tutor sound starts at stream 100 ms" in text
    assert "tutor sound stopped at stream 300 ms, after 200 ms" in text
    assert "mic sent: 0.3 s" in text


def test_both_voices_are_kept_if_asked_for(tmp_path):
    run(tmp_path / "gpt.log", SAYS)
    assert not list(tmp_path.glob("*.wav"))
    run(tmp_path / "gpt.log", SAYS, audio=True)
    [learner], [tutor] = (list(tmp_path.glob(f"*_{w}.wav")) for w in ("learner", "tutor"))
    for path, chunks in ((tutor, 10), (learner, 3)):
        with wave.open(str(path)) as w:
            assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 24000)
            assert w.getnframes() == 2400 * chunks
        assert path.stat().st_mode & 0o077 == 0


def test_no_credentials_are_written(tmp_path, capsys):
    path = tmp_path / "gpt.log"
    run(path, SAYS)
    out = path.read_text() + capsys.readouterr().out
    assert "sk-test" not in out and "Bearer" not in out
    assert "ek_hush" not in out
    assert "header Authorization: <redacted>" in path.read_text()
    assert path.stat().st_mode & 0o077 == 0


def test_the_relay_passes_on_the_same_with_the_log_on_or_off(tmp_path):
    on = run(tmp_path / "gpt.log", SAYS)
    off = run(None, SAYS)
    assert on == off
    ended, got, upstream, observed = off
    assert ended == "client"
    assert [json.loads(r) for r in got] == SENT == [json.loads(r) for r in observed]
    assert [e["type"] for e in upstream if e["type"] != "session.commentary.append"] == [
        "session.start", *["session.input_audio.append"] * 3, "session.input_audio.mute"
    ]
    # The delegation is answered once, by the backend.
    [answer] = [e for e in upstream if e["type"] == "session.commentary.append"]
    assert answer["delegation_id"] == "d1" and answer["event_id"] == "nb_1"


def test_off_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(debug_log, "_BACKEND", tmp_path)
    run(None, SAYS)
    assert list(tmp_path.iterdir()) == []
    assert "GPT-Live" not in capsys.readouterr().out


def test_sessions_add_up_in_one_file_named_from_the_backend(tmp_path, monkeypatch):
    monkeypatch.setattr(debug_log, "_BACKEND", tmp_path / "backend")
    run("../gpt.log")
    run("../gpt.log")
    assert (tmp_path / "gpt.log").read_text().count("SESSION ") == 2


def test_a_broken_log_never_breaks_the_session(tmp_path, monkeypatch):
    def boom(*_, **__):
        raise RuntimeError("log bug")

    monkeypatch.setattr(debug_log.LiveDebugLog, "_frame", boom)
    ended, got, *_ = run(tmp_path / "gpt.log", SAYS)
    assert (ended, len(got)) == ("client", len(SENT))
    # A file that can't be opened is no reason not to talk either.
    ended, got, *_ = run(tmp_path, SAYS)
    assert (ended, len(got)) == ("client", len(SENT))


def test_a_refusal_is_written_down_and_still_raised(tmp_path):
    path = tmp_path / "gpt.log"

    async def main():
        def refuse(connection, request):
            return connection.respond(401, "no such key\n")

        async with websockets.serve(lambda ws: None, "127.0.0.1", 0,
                                    process_request=refuse) as server:
            port = server.sockets[0].getsockname()[1]
            s = settings(live_endpoint=f"ws://127.0.0.1:{port}/", live_debug_log=str(path))
            await relay(App([], 0), s, START)

    with pytest.raises(websockets.InvalidStatus):
        asyncio.run(main())
    text = path.read_text()
    assert "refused with 401" in text and "no such key" in text and "SUMMARY" in text
