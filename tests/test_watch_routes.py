"""The page at /watch and what it asks for (app/watch/routes.py): who gets in, the stream
over a real server, the sound, and the look at everything before a call."""

import http.client
import io
import json
import threading
import time
import wave
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import uvicorn

from app.core.config import get_settings
from app.core.db import Base
from app.main import app
from app.watch import routes
from app.watch.calls import WatchedCalls, get_watched_calls
from app.watch.disk import Disk
from app.watch.ready import lacking, listed
from tests.conftest import bearer, make_token, settings
from tests.test_watch_checks import Talk, hello

KEY = "a key for the tests"
CALL = "2026-12-25_120000_emma_0a1b"
PATHS = ["", "/files/page.js", "/calls", "/ready", "/stream", f"/calls/{CALL}/events",
         f"/calls/{CALL}/summary", f"/calls/{CALL}/sound?start=0&end=1"]


@pytest.fixture
def on(client, tmp_path):
    """The page is there, with one call of yesterday's on disk."""
    kept = WatchedCalls()
    kept.settings = settings(watch_key=KEY, watch_dir=str(tmp_path), admin_user_ids=[uuid4()],
                             watch_name="the test")
    app.dependency_overrides[get_settings] = lambda: kept.settings
    app.dependency_overrides[get_watched_calls] = lambda: kept
    routes._wrong.clear()
    save(tmp_path / CALL, hello().mia("Ich koche gern.").emma("Tschüss, Mia!").quiet(4).end())
    yield kept
    routes._wrong.clear()


def save(folder, talk: Talk) -> None:
    disk = Disk(folder)
    down = up = 0.0
    for e in talk.events():
        if e["k"] == "flow":
            down, up = down + 1.0, up + 1.0
            e |= {"pos_down": down, "pos_up": up}
            disk.sound("tutor", b"\x01\x00" * 24000)
            disk.sound("learner", b"\x02\x00" * 24000)
        disk.line(json.dumps(e))
    head = talk.story.item("call")
    disk.card({"tutor": "Emma", "level": "A1", "bad": head["bad"], "look": head["look"],
               "long": head["long"], "state": "over"})
    disk.close()
    disk.wait()


def enter(client) -> None:
    assert client.post("/watch/key", json={"key": KEY}).status_code == 204


# ---- Who gets in ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", PATHS)
def test_without_a_key_on_the_server_there_is_nothing(client, path):
    assert client.get("/watch" + path).status_code == 404
    assert client.post("/watch/key", json={"key": ""}).status_code == 404


@pytest.mark.parametrize("path", PATHS[2:])
def test_nothing_is_shown_without_the_key(client, on, path):
    assert client.get("/watch" + path).status_code == 401
    client.cookies.set("sprechi_watch", "0" * 64)
    assert client.get("/watch" + path).status_code == 401
    assert client.post("/watch/judge", json={"on": True}).status_code == 401
    assert on.judging is None


def test_a_learners_token_is_no_key(client, on):
    mine = bearer(make_token(on.settings.admin_user_ids[0]))
    assert client.get("/watch/calls", headers=mine).status_code == 401


def test_the_key_gives_a_cookie_that_only_this_page_has(client, on):
    given = client.post("/watch/key", json={"key": f" {KEY}\n"})
    cookie = given.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/watch" in cookie
    assert KEY not in cookie and "secure" not in cookie
    assert client.get("/watch/calls").status_code == 200
    # Behind Render's proxy it is only ever sent over TLS.
    given = client.post("/watch/key", json={"key": KEY}, headers={"x-forwarded-proto": "https"})
    assert "secure" in given.headers["set-cookie"].lower()
    # Another key, and the old cookie opens nothing.
    on.settings = settings(watch_key="another", watch_dir=on.settings.watch_dir)
    assert client.get("/watch/calls").status_code == 401


def test_a_key_cannot_be_guessed(client, on):
    assert client.post("/watch/key", json={"key": "wrong"}).status_code == 401
    assert len(routes._wrong) == 1
    routes._wrong.extend([time.monotonic()] * 10)
    # For a minute nobody gets in, with the right one neither.
    assert client.post("/watch/key", json={"key": KEY}).status_code == 429
    routes._wrong.extend([time.monotonic() - 61] * 10)
    assert client.post("/watch/key", json={"key": KEY}).status_code == 204


# ---- The page ---------------------------------------------------------------------------------

def test_the_page_brings_all_it_needs_itself(client, on):
    page = client.get("/watch")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "http://" not in page.text and "https://" not in page.text
    for name, kind in (("page.css", "text/css"), ("page.js", "text/javascript"),
                       ("icon.svg", "image/svg+xml")):
        assert f"/watch/files/{name}" in page.text
        file = client.get(f"/watch/files/{name}")
        assert file.status_code == 200 and file.headers["content-type"].startswith(kind)
        assert file.headers["cache-control"] == "no-store"
    assert client.get("/watch/files/routes.py").status_code == 404
    assert client.get("/watch/files/..%2Froutes.py").status_code == 404


def test_nobody_keeps_or_frames_what_it_shows(client, on):
    enter(client)
    for path in ("", "/files/page.js", "/calls", f"/calls/{CALL}/events", f"/calls/{CALL}/summary",
                 f"/calls/{CALL}/sound?start=0&end=1"):
        headers = client.get("/watch" + path).headers
        assert headers["cache-control"] == "no-store", path
        assert "default-src 'self'" in headers["content-security-policy"], path
        assert "frame-ancestors 'none'" in headers["content-security-policy"], path


# ---- Calls that are over ---------------------------------------------------------------------------

def test_an_earlier_call_is_read_from_the_disk(client, on):
    enter(client)
    listed = client.get("/watch/calls").json()
    assert [c["call"] for c in listed["calls"]] == [CALL]
    assert listed["calls"][0]["bad"] == 1 and not listed["calls"][0]["running"]
    assert listed["about"]["server"] == "the test" and listed["about"]["last"] is None

    lines = client.get(f"/watch/calls/{CALL}/events").text.splitlines()
    assert json.loads(lines[0])["k"] == "watch" and json.loads(lines[-1])["n"] == len(lines)
    assert client.get(f"/watch/calls/{CALL}/events?since={len(lines) - 2}").text.count("\n") == 1

    text = client.get(f"/watch/calls/{CALL}/summary").text
    assert "Emma said goodbye, but nobody wanted to stop" in text


@pytest.mark.parametrize("id", ["2026-12-25_120000_emma_ffff", "..", "..%2F..%2Fsecret", "x"])
def test_what_is_no_call_is_not_found(client, on, id):
    enter(client)
    for what in ("events", "summary", "sound?start=0&end=1"):
        assert client.get(f"/watch/calls/{id}/{what}").status_code == 404


def test_a_piece_of_it_can_be_heard(client, on):
    enter(client)
    wav = client.get(f"/watch/calls/{CALL}/sound?start=2&end=5")
    assert wav.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(wav.content)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (2, 24000, 2)
        assert w.getnframes() / 24000 == pytest.approx(3.0, abs=0.01)
        assert w.readframes(1) == b"\x01\x00\x02\x00"  # her on the left, the learner on the right
    # Never more than a minute, and never a file that isn't there.
    long = client.get(f"/watch/calls/{CALL}/sound?start=-5&end=99999").content
    assert len(long) <= 44 + 60 * 24000 * 4
    for who in ("tutor", "learner"):
        Path(on.settings.watch_dir, CALL, f"{who}.pcm").unlink()
    assert client.get(f"/watch/calls/{CALL}/sound?start=2&end=5").status_code == 404


def test_nothing_is_played_while_somebody_calls(client, on):
    enter(client)
    on.calls["x"] = SimpleNamespace(running=True)
    assert client.get(f"/watch/calls/{CALL}/sound?start=2&end=5").status_code == 409


# ---- The stream, over a real server -------------------------------------------------------------------

@pytest.fixture
def server(on):
    s = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, lifespan="off",
                                      log_level="warning"))
    thread = threading.Thread(target=s.run, daemon=True)
    thread.start()
    while not s.started:
        time.sleep(0.01)
    yield s.servers[0].sockets[0].getsockname()[1]
    on.stop()  # as when the server is told to stop: the streams end by themselves
    s.should_exit = True
    thread.join(5)
    assert not thread.is_alive()


class Page:
    """The browser's end: reads the stream's events as they come."""

    def __init__(self, port: int, query: str = "") -> None:
        self.http = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
        self.http.request("GET", f"/watch/stream{query}",
                          headers={"Cookie": f"sprechi_watch={routes._token(settings(watch_key=KEY))}",
                                   "Accept": "text/event-stream", "Accept-Encoding": "gzip"})
        self.response = self.http.getresponse()

    def next(self) -> tuple[str, dict]:
        name, data = "", ""
        while line := self.response.readline().decode().rstrip("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data += line[5:].strip()
        return (name, json.loads(data)) if name else self.next()


def test_the_stream_shows_a_call_and_stays_alive(server):
    page = Page(server, f"?call={CALL}")
    assert page.response.status == 200
    assert page.response.headers["content-type"].startswith("text/event-stream")
    assert page.response.headers["cache-control"] == "no-cache"  # FastAPI's, for a stream
    assert "content-encoding" not in page.response.headers  # packed, it would wait to be full
    name, first = page.next()
    assert name == "call" and first["id"] == CALL and first["running"] is False
    assert first["about"]["server"] == "the test"
    kinds = {i["type"] for i in first["items"]}
    assert kinds == {"call", "turn", "voice", "did", "mark", "check"}
    began = time.monotonic()
    name, beat = page.next()
    assert name == "beat" and beat["about"]["judge"] is False
    assert time.monotonic() - began < 3
    page.http.close()


def test_the_page_follows_a_call_that_begins_later(server, on):
    page = Page(server)
    name, nothing = page.next()
    assert name in ("call", "beat") and nothing["id"] is None
    # A call begins (here only what the page needs of it), and goes on.
    talk = hello()
    r = on.calls["c1"] = SimpleNamespace(id="c1", running=True, closed=threading.Event(),
                                         report=lambda *_, **__: None,
                                         story=Talk().story)
    while name != "call" or nothing["id"] != "c1":
        name, nothing = page.next()
    assert nothing["running"] is True and nothing["items"]
    for e in talk.events()[8:]:
        r.story.add(e)
    name, more = page.next()
    while name != "more":
        name, more = page.next()
    assert "Hallo Mia!" in json.dumps(more["items"], ensure_ascii=False)
    page.http.close()


def test_a_call_that_does_not_exist_is_an_empty_page(server):
    page = Page(server, "?call=2026-12-25_120000_emma_ffff")
    assert page.next()[1]["id"] is None
    page.http.close()


# ---- Before a call ------------------------------------------------------------------------------------

def test_before_a_call_it_says_what_works(client, on, monkeypatch):
    async def database() -> tuple[str, str]:
        return "ok", "Answers in 5 ms"

    async def openai(_) -> tuple[str, str]:
        raise ConnectionError("no way out")

    monkeypatch.setattr("app.watch.ready._database", database)
    monkeypatch.setattr("app.watch.ready._openai", openai)
    enter(client)
    states = {r["title"]: (r["state"], r["says"]) for r in client.get("/watch/ready").json()}
    assert states["Whose calls are recorded"] == ("ok", "Only those of 1 account (ADMIN_USER_IDS)")
    assert states["The log can be kept"][0] == "ok"
    assert states["Database"] == ("ok", "Answers in 5 ms")
    assert states["OpenAI"] == ("bad", "ConnectionError: no way out")
    assert states["The app's own work in a call"][0] == "bad"  # BRAIN_ENABLED is off here

    on.settings = settings(watch_key=KEY, brain_enabled=True, brain_whispers=True)
    states = {r["title"]: r["state"] for r in client.get("/watch/ready").json()}
    assert states["Whose calls are recorded"] == "bad" and states["The log can be kept"] == "look"
    assert states["Who can open this page"] == ("ok" if len(KEY) >= 16 else "look")
    assert states["The app's own work in a call"] == "ok"


def test_a_migration_that_was_not_run_is_seen_before_a_call():
    everything = {(t.name, c.name) for t in Base.metadata.sorted_tables for c in t.columns}
    assert ("tutor_sessions", "next_call_at") in everything
    assert lacking(everything) == []
    assert lacking(everything | {("tutor_sessions", "something_new"), ("more", "id")}) == []
    assert lacking(everything - {("tutor_sessions", "next_call_at")}) == [
        "tutor_sessions.next_call_at"]
    assert lacking({x for x in everything if x[0] != "learner_facts"}) == ["learner_facts"]
    assert listed(["a", "b"]) == "a, b" and listed(list("abcdef")) == "a, b, c, d and 2 more"


def test_the_second_opinion_can_be_switched(client, on):
    enter(client)
    assert client.post("/watch/judge", json={"on": True}).json()["judge"] is True
    assert on.judges(on.settings) is True
    assert client.post("/watch/judge", json={"on": False}).json()["judge"] is False


def test_the_page_knows_whether_the_app_talks_to_this_server(client):
    """The first log of a call stayed empty: the app was talking to another server."""
    seen = get_watched_calls().requests
    seen.clear()
    client.get("/health")
    assert not seen  # that is Render's own question, not the app's
    # The app has one as well, as soon as it opens: before anybody signs in.
    client.get("/health", headers={"user-agent": "Dart/3.13 (dart:io)"})
    assert seen[0]["path"] == "/health" and seen[0]["status"] == 200
    client.get("/v1/me", headers={"user-agent": "Dart/3.13 (dart:io)"})
    assert seen[0]["path"] == "/v1/me" and seen[0]["status"] == 401
    assert seen[0]["app"] == "Dart/3.13 (dart:io)" and seen[0]["s"] is not None
