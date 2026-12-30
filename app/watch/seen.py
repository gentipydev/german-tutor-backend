"""Remembers the last requests of the app, so that the page can say whether the app talks
to this server at all. (The first log of a call stayed empty because the app was talking
to another one, and nothing said so.) Only in memory, without tokens or contents."""

import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.watch.calls import WatchedCalls


class SeenRequests:
    def __init__(self, app: ASGIApp, calls: WatchedCalls) -> None:
        self.app = app
        self.calls = calls

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        agent = next((v for k, v in scope.get("headers", ()) if k == b"user-agent"), b"")
        # (As soon as it opens, the app wakes its server with a look at /health. So do others.)
        if scope["type"] not in ("http", "websocket") or not (
                scope["path"].startswith("/v1/")
                or scope["path"] == "/health" and agent.startswith(b"Dart/")):
            await self.app(scope, receive, send)
            return
        seen = {"at": time.time(), "path": scope["path"][:120], "status": None, "s": None,
                "app": agent.decode("latin-1")[:120],
                "how": scope.get("method") or "CALL"}
        self.calls.requests.appendleft(seen)
        began = time.monotonic()

        async def sent(message: Message) -> None:
            if seen["status"] is None:
                kind = message["type"]
                if kind in ("http.response.start", "websocket.http.response.start"):
                    seen["status"] = message["status"]
                elif kind == "websocket.accept":
                    seen["status"] = 101
                elif kind == "websocket.close":  # refused before it was accepted
                    seen["status"] = 403
            await send(message)

        try:
            await self.app(scope, receive, sent)
        finally:
            seen["s"] = round(time.monotonic() - began, 3)
