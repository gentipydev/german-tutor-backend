"""Relays one app WebSocket to one GPT-Live session.

The app never sees the OpenAI key or chooses model, voice or prompt: the
server sends `session.start` itself, then passes audio through. Only the
client events in `_CLIENT_EVENTS` go upstream; everything from OpenAI goes
down unchanged, so the app parses the same events it always did. Each
upstream event is also shown to `on_event` (the session recorder) and to the
session's brain (app/brain/), and with `LIVE_DEBUG_LOG` set, everything either
way is written down (`LiveDebugLog`).

The brain answers GPT-Live's delegations and may send its own events. They go
out through one function that marks them as ours (`nb_<n>`), and an error
GPT-Live raises about one of them is kept from the app: the learner never
sees our mistakes in red under the orb. Only the brain answers delegations;
the app can't."""

import asyncio
import contextlib
import itertools
import json
import logging
from collections.abc import Callable
from typing import Any

import websockets
from fastapi import WebSocket, WebSocketDisconnect

from app.brain.base import OUR_PREFIX, FallbackBrain, LiveBrain, parse, refused_event_id
from app.core.config import Settings
from app.learners.schemas import History, Learner
from app.live.debug_log import LiveDebugLog
from app.live.guard import CallGuard
from app.topics.schemas import TopicContent
from app.tutor.persona import greeting_for, instructions_for, is_mission, mission_greeting
from app.tutor.registry import Tutor

log = logging.getLogger(__name__)

SAMPLE_RATE = 24000

_CLIENT_EVENTS = {
    "session.input_audio.append",
    "session.input_audio.mute",
    "session.input_audio.unmute",
    "session.instructions.append",
    "session.close",
}

# How long the relay waits for a brain to stop (it writes its last findings).
_DETACH_TIMEOUT = 3.0

# And for a phone to take the word that a newer call has replaced this one: it
# may have lost its connection.
_HANG_UP_TIMEOUT = 1.0

# What the app hears then. "idle" is the one reason for which every version of
# it says just "Das Gespräch ist zu Ende."
_REPLACED = {"type": "call.end", "reason": "idle"}


def voice_for(settings: Settings, learner: Learner, tutor: Tutor) -> str:
    """The voice they hear. A tutor with a voice of their own always has it,
    whatever LIVE_VOICES offers: it is the one in all their recordings. Nico
    has LIVE_VOICE, or the one the learner chose for him, while it's offered."""
    if tutor.voice is not None:
        return tutor.voice
    voice = learner.preferences.voice
    if voice not in settings.allowed_voices:  # unset, or no longer offered
        voice = settings.live_voice
    return voice


def session_start(
    settings: Settings,
    learner: Learner,
    history: History = History(),
    memory: Any = None,
    tutor: Tutor | None = None,
    topic: TopicContent | None = None,
    mission: bool = False,
) -> dict:
    """The `session.start` for this learner. `memory` is their LearnerMemory
    (app/brain/memory.py) when the brain is on; `tutor` who speaks (default:
    the one they chose); `topic` the one they come from in the app's Themen
    (one line more in the instructions). With `mission` and a unit of the
    course, the call is its Sprechzeit: the mission's instructions, and a
    first turn that sets the scene."""
    tutor = tutor or learner.tutor
    voice = voice_for(settings, learner, tutor)
    first = (mission_greeting(learner, topic, tutor) if is_mission(topic, mission)
             else greeting_for(learner, history, tutor))
    session: dict = {
        "model": settings.live_model,
        "instructions": instructions_for(
            learner, history, memory=memory, backend=settings.brain_enabled,
            tutor=tutor, topic=topic, mission=mission,
        ),
        "audio": {
            "format": {"type": "audio/pcm", "rate": SAMPLE_RATE},
            "output": {"voice": voice},
        },
        "input": [
            {
                "type": "message",
                "role": "developer",
                "content": [{"type": "input_text", "text": first}],
            }
        ],
    }
    if settings.live_ack_delay_ms is not None:
        session["delegation"] = {
            "type": "client",
            "acknowledgement_delay_ms": settings.live_ack_delay_ms,
        }
    return {"type": "session.start", "session": session}


async def relay(
    app_ws: WebSocket,
    settings: Settings,
    start: dict,
    on_event: Callable[[str], None] = lambda raw: None,
    brain: LiveBrain | None = None,
    guard: CallGuard | None = None,
    replaced: asyncio.Event | None = None,
) -> str:
    """Runs until either side goes. Returns who ended it: "client",
    "upstream", or "error" if a side failed; with a `guard` (a call with
    limits, app/live/guard.py) also "limit", "allowance" or "idle" when the
    guard ended it. Once `replaced` is set the learner has started another
    call (app/live/running.py): this one is hung up for them ("client").
    Without a brain, a `FallbackBrain` answers delegations."""
    brain = brain if brain is not None else FallbackBrain()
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
            ended = await _pass_on(app_ws, upstream, start, on_event, debug, brain,
                                   guard, replaced)
        debug.closed(upstream, ended)
        return ended
    except Exception as e:
        debug.refused(e)
        raise
    finally:
        # Upstream is closed by now, so the brain's last moments aren't billed.
        await stop_brain(brain, debug.note)
        debug.finish()


async def stop_brain(brain: LiveBrain, note: Callable[[str], None] = lambda s: None) -> None:
    """Detaches a brain; a brain that fails or hangs here never ends anything."""
    try:
        async with asyncio.timeout(_DETACH_TIMEOUT):
            await brain.detach()
    except Exception as e:
        log.warning("brain did not stop cleanly: %r", e)
        note(f"BRAIN DETACH FAILED {e!r}")


async def _pass_on(
    app_ws: WebSocket,
    upstream: websockets.ClientConnection,
    start: dict,
    on_event: Callable[[str], None],
    debug: LiveDebugLog,
    brain: LiveBrain,
    guard: CallGuard | None = None,
    replaced: asyncio.Event | None = None,
) -> str:
    debug.sent(json.dumps(start))
    await upstream.send(json.dumps(start))

    ids = itertools.count(1)

    async def send_event(event: dict) -> str | None:
        """Sends one of the brain's events, marked as ours. Returns its id, or
        None if GPT-Live had gone."""
        event_id = f"{OUR_PREFIX}{next(ids)}"
        raw = json.dumps({"type": event["type"], "event_id": event_id, **event})
        debug.sent(raw)
        try:
            await upstream.send(raw)
        except websockets.ConnectionClosed:
            return None
        return event_id

    async def send_app(event: dict) -> None:
        raw = json.dumps(event, ensure_ascii=False)
        debug.to_app(raw)
        try:
            await app_ws.send_text(raw)
        except (WebSocketDisconnect, RuntimeError):  # the app has gone
            pass

    active = brain
    try:
        brain.attach(send_event, send_app, debug.note)
    except Exception as e:
        # A brain that can't start would leave every delegation unanswered:
        # the fallback takes its place for this session.
        log.warning("brain failed to attach: %r; using the fallback", e, exc_info=True)
        debug.note(f"BRAIN ATTACH FAILED {e!r}; the fallback answers delegations")
        active = FallbackBrain()
        active.attach(send_event, send_app, debug.note)

    failures = itertools.count()

    def observe(raw: str) -> None:
        try:
            active.observe(raw)
        except Exception as e:
            if next(failures) == 0:  # once per session; it would repeat every frame
                log.warning("brain failed to observe: %r", e, exc_info=True)
                debug.note(f"BRAIN OBSERVE FAILED {e!r}")

    async def app_to_openai() -> None:
        try:
            while True:
                raw = await app_ws.receive_text()
                event = parse(raw)
                if event is None:
                    debug.from_app(raw, forwarded=False)
                    continue
                kind = event.get("type")
                forward = kind in _CLIENT_EVENTS
                if kind == "session.instructions.append" and (
                    event.get("delegation_id", "") is not None
                ):
                    # Only the brain answers delegations: a delegation id the
                    # app sends becomes null, and so does a missing one
                    # (GPT-Live requires the field). A null passes untouched.
                    event["delegation_id"] = None
                    raw = json.dumps(event, ensure_ascii=False)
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
            on_event(raw)
            observe(raw)
            if guard is not None:
                guard.observe(raw)
            if ours := _refusal_of_ours(raw):
                log.warning("GPT-Live refused the brain's event %s", ours)
                debug.note(f"KEPT FROM THE APP: the error about {ours}")
                continue
            await app_ws.send_text(raw)

    async def hang_up(replaced: asyncio.Event) -> None:
        await replaced.wait()
        debug.note("REPLACED by a newer call of the learner's")
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(_HANG_UP_TIMEOUT):
                await send_app(_REPLACED)

    client = asyncio.create_task(app_to_openai())
    server = asyncio.create_task(openai_to_app())
    tasks = [client, server]
    # The third task, for a call with limits: it ends the call at its time,
    # or when the learner has been silent too long, and tells the app why.
    watch = None
    if guard is not None:
        watch = asyncio.create_task(guard.run(send_event, send_app))
        tasks.append(watch)
    newer = None
    if replaced is not None:
        newer = asyncio.create_task(hang_up(replaced))
        tasks.append(newer)
    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for t in pending:
        t.cancel()
    if active is not brain:  # the relay stops the brain it was given
        await stop_brain(active, debug.note)
    if watch is not None and watch in done and watch.exception() is None:
        debug.note(f"CALL ENDED BY THE SERVER: {watch.result()}")
        return watch.result()
    ended = "client" if client in done or newer in done else "upstream"
    for t in done:
        if (exc := t.exception()) and not isinstance(exc, websockets.ConnectionClosed):
            log.warning("live relay ended: %r", exc)
            debug.note(f"RELAY FAILED {exc!r}")
            ended = "error"
    return ended


def _refusal_of_ours(raw: str) -> str | None:
    """The id of our event that this upstream frame is an error about, if any."""
    if '"error"' not in raw or f'"{OUR_PREFIX}' not in raw:
        return None
    event = parse(raw)
    return refused_event_id(event) if event else None
