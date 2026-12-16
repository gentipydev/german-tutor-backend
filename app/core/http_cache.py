"""Conditional GETs, and how long the server took.

Every JSON answer (200) to a GET under /v1 carries an ETag (the route's own,
else a hash of the body) and a Cache-Control (the route's own, else
`private, no-cache`: the app keeps it, and asks again with If-None-Match). A
GET whose If-None-Match names the ETag gets 304 and no body, so a refresh
that finds nothing new costs no transfer.

Every answer under /v1 also says how long the server took, and its database
work: `Server-Timing: app;dur=12.3, db;dur=4.5;desc="5 statements"`. A write
answered from its idempotency key says so: `Idempotent-Replayed: true`.

A pure ASGI middleware: the WebSocket and everything outside /v1 pass
through untouched."""

import hashlib
import time

from app.core.db import DbWork, db_work

DEFAULT_CACHE_CONTROL = b"private, no-cache"


def etag_of(body: bytes) -> bytes:
    return b'"' + hashlib.sha256(body).hexdigest()[:32].encode() + b'"'


def _opaque(tag: bytes) -> bytes:
    tag = tag.strip()
    return tag[2:] if tag.startswith(b"W/") else tag


def matches(if_none_match: bytes, etag: bytes) -> bool:
    """RFC 9110's weak comparison, as a GET's If-None-Match uses it."""
    if if_none_match.strip() == b"*":
        return True
    mine = _opaque(etag)
    return any(_opaque(tag) == mine for tag in if_none_match.split(b",") if tag.strip())


class ConditionalGet:
    def __init__(self, app, prefix: str = "/v1") -> None:
        self.app = app
        self.prefix = prefix

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(self.prefix):
            return await self.app(scope, receive, send)
        work = DbWork()
        token = db_work.set(work)
        start = time.perf_counter()
        try:
            if scope["method"] == "GET":
                await self._get(scope, receive, send, work, start)
            else:
                await self.app(scope, receive, _timed(send, work, start))
        finally:
            db_work.reset(token)

    async def _get(self, scope, receive, send, work: DbWork, start: float) -> None:
        started: dict | None = None
        chunks: list[bytes] = []

        async def buffer(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = message
                return
            if message["type"] != "http.response.body":
                return await send(message)
            chunks.append(message.get("body", b""))
            if message.get("more_body", False):
                return
            await self._answer(scope, send, started, b"".join(chunks), work, start)

        await self.app(scope, receive, buffer)

    async def _answer(self, scope, send, started: dict, body: bytes, work: DbWork,
                      start: float) -> None:
        headers = [(k, v) for k, v in started.get("headers", [])]
        names = {k.lower() for k, _ in headers}
        status = started["status"]
        json = any(k.lower() == b"content-type" and v.startswith(b"application/json")
                   for k, v in headers)
        if status == 200 and json:
            etag = next((v for k, v in headers if k.lower() == b"etag"), None)
            if etag is None:
                etag = etag_of(body)
                headers.append((b"etag", etag))
            if b"cache-control" not in names:
                headers.append((b"cache-control", DEFAULT_CACHE_CONTROL))
            asked = next((v for k, v in scope.get("headers", [])
                          if k == b"if-none-match"), None)
            if asked is not None and matches(asked, etag):
                kept = [(k, v) for k, v in headers
                        if k.lower() in (b"etag", b"cache-control", b"vary", b"date")]
                kept.append(_timing(work, start))
                await send({"type": "http.response.start", "status": 304, "headers": kept})
                await send({"type": "http.response.body", "body": b""})
                return
        headers.append(_timing(work, start))
        await send({**started, "headers": headers})
        await send({"type": "http.response.body", "body": body})


def _timed(send, work: DbWork, start: float):
    async def wrapped(message):
        if message["type"] == "http.response.start":
            headers = list(message.get("headers", []))
            headers.append(_timing(work, start))
            if work.replayed:
                headers.append((b"idempotent-replayed", b"true"))
            message = {**message, "headers": headers}
        await send(message)

    return wrapped


def _timing(work: DbWork, start: float) -> tuple[bytes, bytes]:
    app = (time.perf_counter() - start) * 1000
    db = work.seconds * 1000
    value = f'app;dur={app:.1f}, db;dur={db:.1f};desc="{work.statements} statements"'
    return (b"server-timing", value.encode())
