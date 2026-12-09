import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket, status

from app.api.deps import current_learner_ws
from app.core.config import Settings, get_settings
from app.learners.repository import LearnerRepository, get_learner_repo
from app.learners.schemas import History, Learner
from app.live.relay import relay, session_start
from app.sessions.recorder import RecorderFactory, get_recorder_factory

router = APIRouter(tags=["live"])
log = logging.getLogger(__name__)


@router.websocket("/live")
async def live(
    websocket: WebSocket,
    learner: Annotated[Learner, Depends(current_learner_ws)],
    settings: Annotated[Settings, Depends(get_settings)],
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
    recorders: Annotated[RecorderFactory, Depends(get_recorder_factory)],
) -> None:
    try:
        history = await learners.history(learner.id)
    except Exception:
        log.exception("could not load session history")
        history = History()
    start = session_start(settings, learner, history)
    recorder = recorders(learner, start)

    await websocket.accept()
    await recorder.start()
    reason = "error"
    try:
        reason = await relay(websocket, settings, start, recorder.observe)
    except Exception as e:  # upstream refused, network, ...
        log.exception("live session failed")
        await websocket.send_json(
            {"type": "error", "error": {"code": "upstream", "message": str(e)}}
        )
    finally:
        # Shielded so the session is closed off even if this task is cancelled.
        await asyncio.shield(recorder.finish(reason))
        try:
            await websocket.close(status.WS_1000_NORMAL_CLOSURE)
        except RuntimeError:
            pass
