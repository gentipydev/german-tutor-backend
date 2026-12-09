"""Relays one app WebSocket to one GPT-Live session.

The app never sees the OpenAI key or chooses model, voice or prompt: the
server sends `session.start` itself, then passes audio through. Only the
client events in `_CLIENT_EVENTS` go upstream; everything from OpenAI goes
down unchanged, so the app parses the same events it always did. Each
upstream event is also shown to `on_event` (the session recorder), and with
`LIVE_DEBUG_LOG` set, everything either way is written down (`LiveDebugLog`).
"""

import asyncio
import json
import logging
from collections.abc import Callable

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from app.core.config import Settings
from app.learners.schemas import History, Learner
from app.live.debug_log import LiveDebugLog
from app.tutor.persona import greeting_for, instructions_for

log = logging.getLogger(__name__)

SAMPLE_RATE = 24000

_CLIENT_EVENTS = {
    "session.input_audio.append",
    "session.input_audio.mute",
    "session.input_audio.unmute",
    "session.instructions.append",
    "session.close",
}


def session_start(settings: Settings, learner: Learner, history: History = History()) -> dict:
    voice = learner.preferences.voice
    if voice not in settings.allowed_voices:  # unset, or no longer offered
        voice = settings.live_voice
    return {
        "type": "session.start",
        "session": {
            "model": settings.live_model,
            "instructions": instructions_for(learner, history),
            "audio": {
                "format": {"type": "audio/pcm", "rate": SAMPLE_RATE},
                "output": {"voice": voice},
            },
            "input": [
                {
                    "type": "message",
                    "role": "developer",
                    "content": [
                        {"type": "input_text", "text": greeting_for(learner, history)}
                    ],
                }
            ],
        },
    }


def _decline_delegation(event: dict) -> str | None:
    d = event.get("delegation")
    if not isinstance(d, dict):
        return None
    return json.dumps({
        "type": "session.instructions.append",
        "delegation_id": d.get("id"),
        "content": "No backend tool is available. Answer the learner directly yourself.",
    })


async def relay(
    app_ws: WebSocket,
    settings: Settings,
    start: dict,
    on_event: Callable[[str], None] = lambda raw: None,
) -> str:
    """Runs until either side goes. Returns who ended it: "client",
    "upstream", or "error" if a side failed."""
    key = settings.openai_api_key.get_secret_value()
    debug = LiveDebugLog.for_session(settings)
    debug.opened(settings.live_endpoint, start)
    try:
        async with websockets.connect(
            settings.live_endpoint,
            additional_headers={"Authorization": f"Bearer {key}"},
            ping_interval=20,
            max_size=None,
        ) as upstream:
            debug.connected(upstream)
            ended = await _pass_on(app_ws, upstream, start, on_event, debug)
        debug.closed(upstream, ended)
        return ended
    except Exception as e:
        debug.refused(e)
        raise
    finally:
        debug.finish()


async def _pass_on(
    app_ws: WebSocket,
    upstream: websockets.ClientConnection,
    start: dict,
    on_event: Callable[[str], None],
    debug: LiveDebugLog,
) -> str:
    async def send(raw: str) -> None:
        debug.sent(raw)
        await upstream.send(raw)

    await send(json.dumps(start))

    async def app_to_openai() -> None:
        try:
            while True:
                raw = await app_ws.receive_text()
                try:
                    event = json.loads(raw)
                except ValueError:
                    debug.from_app(raw, forwarded=False)
                    continue
                forward = event.get("type") in _CLIENT_EVENTS
                debug.from_app(raw, forwarded=forward)
                if forward:
                    await upstream.send(raw)
        except WebSocketDisconnect as e:
            debug.note(f"APP DISCONNECTED code={e.code} reason={e.reason!r}")

    async def openai_to_app() -> None:
        async for raw in upstream:
            debug.received(raw)
            if isinstance(raw, bytes):
                continue
            if '"session.delegation.created"' in raw:
                reply = _decline_delegation(json.loads(raw))
                if reply:
                    await send(reply)
            on_event(raw)
            await app_ws.send_text(raw)

    client = asyncio.create_task(app_to_openai())
    server = asyncio.create_task(openai_to_app())
    done, pending = await asyncio.wait(
        [client, server], return_when=asyncio.FIRST_COMPLETED
    )
    for t in pending:
        t.cancel()
    ended = "client" if client in done else "upstream"
    for t in done:
        if (exc := t.exception()) and not isinstance(exc, websockets.ConnectionClosed):
            log.warning("live relay ended: %r", exc)
            debug.note(f"RELAY FAILED {exc!r}")
            ended = "error"
    return ended
