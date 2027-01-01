import asyncio
import json
import logging
import time
from collections.abc import Awaitable
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, TypeVar

from fastapi import (
    APIRouter,
    Depends,
    Query,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)

from app.api.deps import current_learner_ws
from app.brain.base import FallbackBrain, LiveBrain
from app.brain.memory import UNLOADED, LearnerMemory
from app.brain.repository import MemoryRepository, get_memory_repo
from app.brain.review import ReviewSpawner, get_review_spawner
from app.brain.session import BrainFactory, NextCalls, get_brain_factory
from app.content.topics import ContentCache, get_content_cache
from app.core.config import Settings, get_settings
from app.core.course import heard_in_a_call
from app.core.features import is_on
from app.learners.repository import LearnerRepository, get_learner_repo
from app.learners.schemas import History, Learner
from app.live.call import CallSpec, asked_for
from app.live.extras import Extra, Extras, Moment, get_extras, safely
from app.live.guard import CallGuard
from app.live.line import GONE, Line
from app.live.relay import relay, session_start, stop_brain
from app.live.running import RunningCalls, get_running_calls
from app.live.unit_result import unit_result
from app.sessions.allowance import (
    Allowance,
    CallLog,
    CallPlan,
    Used,
    decide_call,
    get_call_log,
    open_call,
)
from app.sessions.recorder import (
    CallMeta,
    Recorder,
    RecorderFactory,
    get_recorder_factory,
    session_row,
)
from app.topics.repository import TopicRepository, get_topic_repo
from app.topics.schemas import TOPIC_ID, TopicContent
from app.tutor.registry import tutor_named
from app.watch.calls import WatchedCalls, get_watched_calls
from app.watch.reports import report

router = APIRouter(tags=["live"])
log = logging.getLogger(__name__)

T = TypeVar("T")

# How long a session waits for the learner's records, and for its own row in
# the database, before starting without.
LOAD_TIMEOUT = 2.0

# What the app hears when a call fails. Why it failed is only in the log.
CALL_FAILED = {"type": "error", "error": {
    "code": "upstream", "message": "The conversation could not be started or was cut off."}}


@router.websocket("/live")
async def live(
    websocket: WebSocket,
    learner: Annotated[Learner, Depends(current_learner_ws)],
    settings: Annotated[Settings, Depends(get_settings)],
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
    recorders: Annotated[RecorderFactory, Depends(get_recorder_factory)],
    brains: Annotated[BrainFactory, Depends(get_brain_factory)],
    memories: Annotated[MemoryRepository, Depends(get_memory_repo)],
    reviews: Annotated[ReviewSpawner | None, Depends(get_review_spawner)],
    content: Annotated[ContentCache, Depends(get_content_cache)],
    topics: Annotated[TopicRepository, Depends(get_topic_repo)],
    calls: Annotated[CallLog, Depends(get_call_log)],
    running: Annotated[RunningCalls, Depends(get_running_calls)],
    extras: Annotated[Extras, Depends(get_extras)] = (),
    watched_calls: Annotated[WatchedCalls | None, Depends(get_watched_calls)] = None,
    tutor: str | None = None,
    topic: str | None = None,
    mode: str | None = None,
    can_resume: bool = False,
    resume: str | None = None,
    away: Annotated[float, Query(allow_inf_nan=False)] = 0,
    can_call: bool = False,
    can: str | None = None,
    play: str | None = None,
    item: str | None = None,
    round_: Annotated[int | None, Query(alias="round")] = None,
) -> None:
    """`?tutor=emma`: who the app shows. It counts for this conversation over
    the saved choice, so the face and the voice are always the same person's,
    also when another device chose differently since. An app that says nothing,
    or names one this server doesn't have, gets the saved choice.

    `?topic=homeoffice`: the topic the learner comes from in Themen ("Diskutier
    es live"): one line about it in the tutor's instructions, nothing else.
    One this server doesn't have, or can't read in time, adds nothing.

    `?mode=mission` with a unit of the course (the course, phase 3): the
    unit's Sprechzeit, a role play with the mission's instructions. Anything
    else is a free conversation.

    **Limits** (the levels in CALL_LIMIT_LEVELS, app/sessions/allowance.py):
    a call that would start with the week's live minutes used up is refused
    calmly (`call.refused`, then closed; nothing starts, nothing is billed);
    any other gets its limit and the idle guard (app/live/guard.py), and the
    app is told them first (`call.limits`, with the session's id; a mission
    too). Other levels' free calls have none and run exactly as before.

    **One running call per learner** (app/live/running.py): a call that starts
    ends the one before it, also when several are started together.

    **A connection that breaks** (app/live/line.py): an app that asks with
    `?can_resume=1` is told an id first (`call.line`). If its connection
    breaks, the call goes on for RESUME_WITHIN_SECONDS, and the app comes back
    to it with `?resume=<id>&away=<seconds without a word from us>`; a 410
    says that the call is over.

    **The next call** (app/brain/next_call.py): with `?can_call=1` the app can
    set a notification for the time the two agree on (`tutor.call`). Not in a
    Sprechzeit, where the tutor plays a role.

    **What else the app can do**: `?can=call,help`, one name for each thing
    (`CallSpec.can`); `can_call=1` is the first app's way to say `call`. What a
    feature adds to a call is in app/live/extras.py; `?play=exam&item=dtz.1` asks
    one for a conversation with a script of its own (`Play`), `&round=2` for one of its
    rounds. An extra this server doesn't have, or can't read in time, gives the usual
    conversation; an app that can say that it didn't work (`can=no_play`) is refused
    instead (`call.refused`, reason "play"), and nothing starts.

    **A watched call** (app/watch/): the app is told so (`call.watch`), and one that
    knows it says from then on what happens on the phone (`call.log`)."""
    if resume is not None:
        await _come_back(websocket, running.find(learner.id, resume), away)
        return
    on_screen = tutor_named(tutor)
    if on_screen is not None and on_screen != learner.tutor:
        learner = learner.model_copy(update={
            "preferences": learner.preferences.model_copy(update={"tutor": on_screen.id}),
        })
    watched = (watched_calls.begin(settings, learner, websocket.headers)
               if watched_calls is not None else None)
    extras = [e for e in extras if is_on(e.name, settings)]
    history, memory, on_topic, *brought = await asyncio.gather(
        _load("session history", learners.history(learner.id), History(loaded=False)),
        _load("memory", memories.load(learner.id), UNLOADED)
        if settings.brain_enabled else _nothing(),
        _load("topic", _topic_named(topic, content, topics), None),
        *(_load(e.name, e.load(learner, item if e.name == play else None), None)
          for e in extras),
    )
    does = heard_in_a_call(settings, learner,
                           asked_for(can) | ({"call"} if can_call else set()))
    call = _call(settings, on_topic, mode, does,
                 {e.name: b for e, b in zip(extras, brought, strict=True)}, round_)
    for e in extras:
        if e.name == play:
            call = _played(call, e, Moment(learner, history, memory, call, learner.tutor,
                                           datetime.now(UTC)), item)
    if play is not None and call.play is None and "no_play" in call.can:
        await _refuse(websocket, "play")
        return
    seconds = call.play.seconds if call.play else None
    start = session_start(settings, learner, history, memory, call=call, extras=extras)
    report("prompt", lambda: {"text": start["session"]["instructions"],
                              "first": start["session"]["input"][0]["content"][0]["text"]})
    topic_id = call.topic.id if call.topic else None
    row = session_row(learner, start, topic_id=topic_id, mode=call.mode,
                      review=settings.brain_enabled, not_kept=call.not_kept,
                      begun=call.play.begun if call.play else None)
    line = Line(settings.resume_within_seconds if can_resume else 0)
    async with running.turn(learner.id):
        opening = asyncio.create_task(open_call(settings, calls, learner, call.mode, row,
                                                seconds=seconds))
        await asyncio.wait({opening}, timeout=LOAD_TIMEOUT)
        late = None if opening.done() else opening
        # Unreadable: the week counts as unused (the call's own limit stays).
        opened = decide_call(settings, learner, call.mode, Used(), datetime.now(UTC),
                             seconds)
        if late is None:
            opened = await _load("allowance", opening, opened)
        else:
            log.warning("the learner's week takes too long to read; starting without")
        plan, allowance = opened.plan, opened.allowance
        if plan is not None:
            replaced = running.began(learner.id, line)
    if plan is None:
        await _refuse(websocket, "allowance", allowance)
        return
    recorder = recorders(learner, start, call=CallMeta(
        topic_id=topic_id, mode=call.mode, limit_seconds=plan.limit_seconds,
        session_id=row["id"] if late else opened.session_id, opening=late))
    offer_call = "call" in call.can and history.offer_call
    report("call", lambda: {
        "session": recorder.session_id, "mode": call.mode, "topic": topic_id,
        "limit": plan.limit_seconds, "ends_by": plan.ends_by, "can": sorted(call.can),
        "offers": offer_call, "sessions": history.sessions if history.loaded else None,
        "brain": settings.brain_enabled, "saves": recorder.session_id is not None,
        "features": [e.name for e in extras], "model": row["model"], "voice": row["voice"]})
    reason = "error"
    guard: CallGuard | None = None
    brain: LiveBrain = FallbackBrain()
    carrying: asyncio.Task | None = None
    try:
        await websocket.accept()
        carrying = asyncio.create_task(line.carry(websocket))
        await recorder.start(replaced.set)
        if watched is not None:
            await _tell(line, {"type": "call.watch"})
        if line.within:
            await _tell(line, {"type": "call.line", "id": line.id, "within": line.within})
        if plan.limited or call.scripted:
            await _tell_limits(line, plan, allowance, recorder, call.topic)
        if call.play is not None and call.play.tells is not None:
            await _tell(line, call.play.tells)
        call = replace(call, seconds=plan.limit_seconds)
        next_calls = NextCalls(minutes_back=allowance.renews_at
                               if plan.ends_by == "allowance" else None)
        brain = _brain_for(brains, learner, history, memory, recorder, call, next_calls,
                           extras)
        # A call with limits has its guard; a mission has one too, for its result.
        guard = (CallGuard(plan, offer_call=offer_call,
                           scene=call.play.scene if call.play else None)
                 if plan.limited or call.scripted else None)
        reason = await relay(line, settings, start, recorder.observe, brain=brain,
                             guard=guard, replaced=replaced)
    except WebSocketDisconnect:  # the phone hung up before we answered it
        reason = "client"
    except Exception:  # upstream refused, network, ...
        log.exception("live session failed")
        await _tell(line, CALL_FAILED)
    finally:
        report("result", reason=reason)
        running.ended(learner.id, replaced)
        result = _result(call, guard)
        # Shielded so the session is closed off, and its review started, even
        # if this task is cancelled.
        await asyncio.shield(_close_off(brain, recorder, reason, reviews, result,
                                        topics, learner, call.topic))
        await line.close()
        if carrying is not None:
            await carrying


def _call(settings: Settings, topic: TopicContent | None, mode: str | None,
          can: frozenset[str], brought: dict[str, object], round: int | None) -> CallSpec:
    """What this conversation is. The next call needs the brain, and no role
    play agrees on one."""
    call = replace(CallSpec.of(topic, mode == "mission", can, brought), round=round)
    if call.mission or not settings.brain_enabled:
        call = replace(call, can=call.can - {"call"})
    return call


def _played(call: CallSpec, extra: Extra, m: Moment, item: str | None) -> CallSpec:
    """The conversation the app asked `extra` for, if it has one."""
    play = safely(f"{extra.name}: its play", lambda: extra.play(m, item), None)
    if play is None:
        return call
    return replace(call, mode=play.mode, topic=None, play=play, can=call.can - {"call"})


async def _come_back(websocket: WebSocket, line: Line | None, away: float) -> None:
    """The phone's next connection takes its place in the running call."""
    if line is None:
        await websocket.send_denial_response(Response(status_code=status.HTTP_410_GONE))
        return
    await websocket.accept()
    await line.carry(websocket, away)


async def _load(what: str, loading: Awaitable[T], fallback: T) -> T:
    """Their records, or `fallback` if they can't be read in time: a slow
    or broken database never stops a conversation."""
    began = time.monotonic()
    try:
        loaded = await asyncio.wait_for(loading, LOAD_TIMEOUT)
    except Exception as e:
        log.warning("could not load the learner's %s; starting without", what,
                    exc_info=True)
        report("load", what=what, ok=False, s=time.monotonic() - began, error=repr(e))
        return fallback
    report("load", what=what, ok=True, s=time.monotonic() - began)
    return loaded


async def _nothing() -> LearnerMemory | None:
    return None


async def _topic_named(topic: str | None, content: ContentCache,
                       topics: TopicRepository) -> TopicContent | None:
    """The topic of that id (from the content cache), or None."""
    if not topic or not TOPIC_ID.match(topic):
        return None
    return (await content.topics(topics.content)).by_id.get(topic)


async def _refuse(websocket: WebSocket, reason: str,
                  allowance: Allowance | None = None) -> None:
    """The week's live minutes are used up ("allowance"), or what the call was to play
    isn't there ("play"): said calmly, as a message the app knows (never an error), and
    closed. Every app from before "play" takes any reason for the minutes."""
    refused: dict = {"type": "call.refused", "reason": reason}
    if allowance is not None:
        refused["allowance"] = allowance.model_dump(mode="json")
    report("refusal", reason=reason, left=allowance.left_seconds if allowance else None)
    await websocket.accept()
    await websocket.send_json(refused)
    await _hang_up(websocket)


async def _hang_up(websocket: WebSocket) -> None:
    with suppress(*GONE):
        await websocket.close(status.WS_1000_NORMAL_CLOSURE)


async def _tell(line: Line, event: dict) -> None:
    report("out", event=event)
    await line.send_text(json.dumps(event, ensure_ascii=False))


async def _tell_limits(line: Line, plan: CallPlan, allowance: Allowance,
                       recorder: Recorder, topic: TopicContent | None) -> None:
    """What the app needs for the ring of time and the recap: the session's
    id, the call's mode and limit (null: none), and which limit it is."""
    await _tell(line, {
        "type": "call.limits",
        "session_id": str(recorder.session_id) if recorder.session_id else None,
        "mode": plan.mode,
        "topic": topic.id if topic else None,
        "limit_seconds": plan.limit_seconds,
        "ends_by": plan.ends_by,
        "allowance": allowance.model_dump(mode="json"),
    })


def _result(call: CallSpec, guard: CallGuard | None) -> dict | None:
    """A role play's result, from what the guard heard the learner say."""
    if not call.scripted or guard is None:
        return None
    try:
        if call.play is not None:
            return (call.play.result(guard.learner_turns(), guard.elapsed)
                    if call.play.result else None)
        return unit_result(call.topic, guard.learner_turns(), guard.elapsed)
    except Exception:
        log.exception("could not work out the mission's result")
        return None


def _brain_for(
    brains: BrainFactory, learner: Learner, history: History, memory: object,
    recorder: Recorder, call: CallSpec, calls: NextCalls, extras: Extras,
) -> LiveBrain:
    """This session's brain; one that can't be built is replaced by the
    fallback, which still answers every delegation."""
    m = Moment(learner, history, memory, call, learner.tutor, datetime.now(UTC))
    parts = [safely(f"{e.name}: its part", lambda e=e: e.part(m), None) for e in extras]
    try:
        return brains(
            learner=learner, history=history, memory=memory,
            session_id=recorder.session_id, call=call,
            calls=calls if "call" in call.can else None,
            parts=[p for p in parts if p is not None],
        )
    except Exception:
        log.exception("could not build the brain; delegations get the fallback")
        return FallbackBrain()


async def _close_off(brain: LiveBrain, recorder: Recorder, reason: str,
                     reviews: ReviewSpawner | None, result: dict | None = None,
                     topics: TopicRepository | None = None,
                     learner: Learner | None = None,
                     topic: TopicContent | None = None) -> None:
    await stop_brain(brain)
    await recorder.finish(reason, result)
    if result and result.get("done") and topics is not None and topic is not None:
        try:  # the Sprechzeit's mark on its unit: the server's own to set
            await topics.station_done(learner.id, topic.id, "sprechzeit",
                                      datetime.now(UTC))
        except Exception:
            log.exception("could not mark the Sprechzeit done")
    if reviews is not None and recorder.session_id is not None:
        try:  # in the background: gpt-6-sol takes a while
            reviews(recorder.session_id)
        except Exception:
            log.exception("could not start the session's review")
    else:
        report("review", state="none")
