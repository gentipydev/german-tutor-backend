"""`/watch`: a call as it runs, in a browser (app/watch/).

Without WATCH_KEY none of this is there (404). The page itself holds nothing private; what
it shows comes from here, for whoever has given the key (kept as a cookie that scripts and
other sites can't read). It isn't under `/v1`: that is the app's, whose answers are kept
back to be compared (app/core/http_cache.py), and a stream never ends."""

import asyncio
import hashlib
import hmac
import json
import time
from collections import deque
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.watch.calls import WatchedCalls, folder_of, get_watched_calls
from app.watch.ready import ready
from app.watch.sound import clip
from app.watch.summary import summary

_PAGE = Path(__file__).parent / "page"
_FILES = {"page.css": "text/css", "page.js": "text/javascript", "icon.svg": "image/svg+xml"}

_COOKIE = "sprechi_watch"
_EVERY = 0.25  # seconds between two looks for something new
_BEAT = 2.0  # the page takes a stream this quiet for broken (it waits three of them)

_wrong: deque[float] = deque(maxlen=10)  # when a wrong key was given


def _on(settings: Annotated[Settings, Depends(get_settings)]) -> Settings:
    if settings.watch_key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return settings


def _token(settings: Settings) -> str:
    key = settings.watch_key.get_secret_value()
    return hmac.new(key.encode(), b"the watch's cookie", hashlib.sha256).hexdigest()


def _known(settings: Annotated[Settings, Depends(_on)],
           sprechi_watch: Annotated[str | None, Cookie()] = None) -> Settings:
    if not hmac.compare_digest((sprechi_watch or "").encode(), _token(settings).encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED)
    return settings


On = Annotated[Settings, Depends(_on)]
Known = Annotated[Settings, Depends(_known)]
Calls = Annotated[WatchedCalls, Depends(get_watched_calls)]


def _private(response: Response) -> None:
    response.headers.update({
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; "
                                   "base-uri 'none'; form-action 'self'",
    })


router = APIRouter(prefix="/watch", tags=["watch"], include_in_schema=False,
                   dependencies=[Depends(_private)])


# ---- The page and its key --------------------------------------------------------------

def _file(name: str, kind: str) -> Response:
    # (Its headers are set here: those of a dependency don't reach a response of our own.)
    response = FileResponse(_PAGE / name, media_type=kind)
    _private(response)
    return response


@router.get("")
def page(_: On) -> Response:
    return _file("index.html", "text/html; charset=utf-8")


@router.get("/files/{name}")
def file(name: str, _: On) -> Response:
    if name not in _FILES:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return _file(name, _FILES[name])


class Key(BaseModel):
    key: str


@router.post("/key", status_code=status.HTTP_204_NO_CONTENT)
async def give_key(given: Key, request: Request, response: Response, settings: On) -> None:
    now = time.monotonic()
    if len(_wrong) == _wrong.maxlen and now - _wrong[0] < 60:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS)
    right = settings.watch_key.get_secret_value()
    if not hmac.compare_digest(given.key.strip().encode(), right.encode()):
        _wrong.append(now)
        await asyncio.sleep(0.5)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED)
    # (Behind Render's proxy the server itself is spoken to without TLS.)
    secure = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))
    response.set_cookie(_COOKIE, _token(settings), max_age=90 * 86400, path="/watch",
                        httponly=True, samesite="strict", secure=secure)


# ---- What it shows ------------------------------------------------------------------------

def _about(settings: Settings, calls: WatchedCalls) -> dict:
    """What is true whether or not somebody calls."""
    now = time.time()
    last = calls.requests[0] if calls.requests else None
    return {
        "server": settings.watch_name, "up": round(now - calls.since),
        "judge": calls.judges(settings),
        "last": {**last, "ago": round(now - last["at"])} if last else None,
        "missed": {**calls.missed, "ago": round(now - calls.missed["at"])}
        if calls.missed else None,
    }


@router.get("/calls")
async def all_calls(settings: Known, calls: Calls) -> dict:
    return {"about": _about(settings, calls),
            "calls": await asyncio.to_thread(calls.known, settings)}


@router.get("/ready")
async def is_ready(settings: Known, calls: Calls) -> list[dict]:
    return await ready(settings, calls)


@router.get("/stream", response_class=EventSourceResponse)
async def stream(settings: Known, calls: Calls, call: str | None = None
                 ) -> AsyncIterator[ServerSentEvent]:
    """The call that runs (or the last one), or the one named. First everything, as `call`;
    then, as `more`, whatever has changed; and a `beat` in between, so that a page whose
    connection has gone notices."""
    shown, rev, said = "", 0, 0.0
    found = None if call is None else await calls.find(call, settings)
    while not calls.stopping:
        if call is None:
            latest = calls.latest()
            id, story = (latest.id, latest.story) if latest is not None else (None, None)
            running = latest is not None and not latest.closed.is_set()
        else:
            id, story = (call, found[1]) if found is not None else (None, None)
            running = call in calls.calls and not calls.calls[call].closed.is_set()
        now = time.monotonic()
        if id != shown:
            shown, rev = id, story.rev if story is not None else 0
            yield _event("call", id=id, running=running, about=_about(settings, calls),
                         items=story.changes() if story is not None else [])
        elif story is not None and story.rev != rev:
            since, rev = rev, story.rev
            yield _event("more", id=id, running=running, items=story.changes(since))
        elif now - said >= _BEAT:
            yield _event("beat", id=id, running=running, about=_about(settings, calls))
        else:
            await asyncio.sleep(_EVERY)
            continue
        said = now
        await asyncio.sleep(_EVERY)


def _event(name: str, **data: object) -> ServerSentEvent:
    return ServerSentEvent(event=name, raw_data=json.dumps(data, ensure_ascii=False,
                                                           separators=(",", ":")))


class Judging(BaseModel):
    on: bool


@router.post("/judge")
async def judge(wanted: Judging, settings: Known, calls: Calls) -> dict:
    """The second opinion, on or off. It costs about 1.5 cents for ten minutes."""
    calls.judge(wanted.on, settings)
    return _about(settings, calls)


# ---- One call, to keep or to listen to ---------------------------------------------------------

async def _found(id: str, settings: Settings, calls: WatchedCalls):
    found = await calls.find(id, settings)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return found


@router.get("/calls/{id}/events")
async def events(id: str, settings: Known, calls: Calls, since: int = 0) -> Response:
    """Everything that was taken down: one event a line."""
    found, _ = await _found(id, settings, calls)
    lines = "\n".join(json.dumps(e, ensure_ascii=False) for e in found[max(0, since):])
    response = PlainTextResponse(lines)
    _private(response)
    return response


@router.get("/calls/{id}/summary")
async def as_text(id: str, settings: Known, calls: Calls) -> Response:
    _, story = await _found(id, settings, calls)
    response = PlainTextResponse(summary(story))
    _private(response)
    return response


@router.get("/calls/{id}/sound")
async def sound(id: str, start: float, end: float, settings: Known, calls: Calls) -> Response:
    """A piece of it, both voices. Not while somebody is calling: their microphone would
    hear it."""
    found, _ = await _found(id, settings, calls)
    if any(r.running for r in calls.calls.values()):
        raise HTTPException(status.HTTP_409_CONFLICT)
    if not settings.watch_dir:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    wav = await asyncio.to_thread(clip, folder_of(settings) / id, found, start, end)
    if wav is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    response = Response(wav, media_type="audio/wav")
    _private(response)
    return response
