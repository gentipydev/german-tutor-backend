"""The learner's live minutes and calls (the course, phase 3).

`GET /v1/me/allowance`: what is left of the week's live minutes (also in
`/v1/bootstrap`); the app asks again after each call. `GET /v1/me/calls/{id}`:
one of their calls, for the recap card after a Sprechzeit (its id comes with
`call.limits` as the call starts). `GET /v1/me/next-call`: what they agreed on
in the conversation that has just ended. The app hears of it while the two talk
(`tutor.call`), but not of what was said in the last moments: so it asks once
more, right afterwards."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.deps import current_learner
from app.core.config import Settings, get_settings
from app.learners.repository import LearnerRepository, get_learner_repo
from app.learners.schemas import Learner
from app.sessions.allowance import Allowance, CallLog, CallRecord, allowance_for, get_call_log

router = APIRouter(tags=["calls"])


@router.get("/me/allowance")
async def my_allowance(
    learner: Annotated[Learner, Depends(current_learner)],
    settings: Annotated[Settings, Depends(get_settings)],
    calls: Annotated[CallLog, Depends(get_call_log)],
) -> Allowance:
    """Whether their calls are limited, and how much of the week is left."""
    return await allowance_for(settings, calls, learner)


class NextCallOut(BaseModel):
    at: datetime
    # The tutor's question, once it is written.
    question_de: str | None


class JustAgreed(BaseModel):
    # Null: they agreed on none in their last conversation, or its time is over.
    call: NextCallOut | None


@router.get("/me/next-call")
async def my_next_call(
    learner: Annotated[Learner, Depends(current_learner)],
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
) -> JustAgreed:
    """The next call agreed on in their last conversation, whatever was cancelled
    on the phone since: only to be asked right after a conversation."""
    found = await learners.just_agreed(learner.id, datetime.now(UTC))
    return JustAgreed(call=NextCallOut(at=found.at, question_de=found.question)
                      if found else None)


@router.get("/me/calls/{session_id}")
async def my_call(
    session_id: UUID,
    learner: Annotated[Learner, Depends(current_learner)],
    calls: Annotated[CallLog, Depends(get_call_log)],
) -> CallRecord:
    """One of their calls. Another learner's is as unknown as none."""
    found = await calls.call(learner.id, session_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such call")
    return found
