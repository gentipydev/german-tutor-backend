import asyncio
import logging
from collections.abc import Awaitable
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, WebSocket, status

from app.api.deps import current_learner_ws
from app.brain.base import FallbackBrain, LiveBrain
from app.brain.memory import UNLOADED, LearnerMemory
from app.brain.repository import MemoryRepository, get_memory_repo
from app.brain.review import ReviewSpawner, get_review_spawner
from app.brain.session import BrainFactory, get_brain_factory
from app.content.topics import ContentCache, get_content_cache
from app.core.config import Settings, get_settings
from app.learners.repository import LearnerRepository, get_learner_repo
from app.learners.schemas import History, Learner
from app.live.relay import relay, session_start, stop_brain
from app.sessions.recorder import Recorder, RecorderFactory, get_recorder_factory
from app.topics.repository import TopicRepository, get_topic_repo
from app.topics.schemas import TOPIC_ID, TopicContent
from app.tutor.registry import tutor_named

router = APIRouter(tags=["live"])
log = logging.getLogger(__name__)

T = TypeVar("T")

# How long a session waits for the learner's records before starting without.
LOAD_TIMEOUT = 2.0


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
    tutor: str | None = None,
    topic: str | None = None,
) -> None:
    """`?tutor=emma`: who the app shows. It counts for this conversation over
    the saved choice, so the face and the voice are always the same person's,
    also when another device chose differently since. An app that says nothing,
    or names one this server doesn't have, gets the saved choice.

    `?topic=homeoffice`: the topic the learner comes from in Themen ("Diskutier
    es live"): one line about it in the tutor's instructions, nothing else.
    One this server doesn't have, or can't read in time, adds nothing."""
    on_screen = tutor_named(tutor)
    if on_screen is not None and on_screen != learner.tutor:
        learner = learner.model_copy(update={
            "preferences": learner.preferences.model_copy(update={"tutor": on_screen.id}),
        })
    history, memory, on_topic = await asyncio.gather(
        _load("session history", learners.history(learner.id), History(loaded=False)),
        _load("memory", memories.load(learner.id), UNLOADED)
        if settings.brain_enabled else _nothing(),
        _load("topic", _topic_named(topic, content, topics), None),
    )
    start = session_start(settings, learner, history, memory, topic=on_topic)
    recorder = recorders(learner, start)

    await websocket.accept()
    await recorder.start()
    brain = _brain_for(brains, learner, history, memory, recorder)
    reason = "error"
    try:
        reason = await relay(websocket, settings, start, recorder.observe, brain=brain)
    except Exception as e:  # upstream refused, network, ...
        log.exception("live session failed")
        await websocket.send_json(
            {"type": "error", "error": {"code": "upstream", "message": str(e)}}
        )
    finally:
        # Shielded so the session is closed off, and its review started, even
        # if this task is cancelled.
        await asyncio.shield(_close_off(brain, recorder, reason, reviews))
        try:
            await websocket.close(status.WS_1000_NORMAL_CLOSURE)
        except RuntimeError:
            pass


async def _load(what: str, loading: Awaitable[T], fallback: T) -> T:
    """Their records, or `fallback` if they can't be read in time: a slow
    or broken database never stops a conversation."""
    try:
        return await asyncio.wait_for(loading, LOAD_TIMEOUT)
    except Exception:
        log.warning("could not load the learner's %s; starting without", what,
                    exc_info=True)
        return fallback


async def _nothing() -> LearnerMemory | None:
    return None


async def _topic_named(topic: str | None, content: ContentCache,
                       topics: TopicRepository) -> TopicContent | None:
    """The topic of that id (from the content cache), or None."""
    if not topic or not TOPIC_ID.match(topic):
        return None
    return (await content.topics(topics.content)).by_id.get(topic)


def _brain_for(
    brains: BrainFactory, learner: Learner, history: History, memory: object,
    recorder: Recorder,
) -> LiveBrain:
    """This session's brain; one that can't be built is replaced by the
    fallback, which still answers every delegation."""
    try:
        return brains(
            learner=learner, history=history, memory=memory,
            session_id=recorder.session_id,
        )
    except Exception:
        log.exception("could not build the brain; delegations get the fallback")
        return FallbackBrain()


async def _close_off(brain: LiveBrain, recorder: Recorder, reason: str,
                     reviews: ReviewSpawner | None) -> None:
    await stop_brain(brain)
    await recorder.finish(reason)
    if reviews is not None and recorder.session_id is not None:
        try:  # in the background: gpt-6-sol takes a while
            reviews(recorder.session_id)
        except Exception:
            log.exception("could not start the session's review")
