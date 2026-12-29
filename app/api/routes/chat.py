"""Text talk (app/chat/): the learner writes with their tutor.

- `GET /v1/me/chat`: the page: the newest lines with this tutor, his first line if no
  conversation is open, and how many messages are left today.
- `POST /v1/me/chat/messages`: a message; the answer comes as it is written, as
  server-sent events (app/chat/answers.py). It needs an `Idempotency-Key`: a message
  counts once, however often the phone sends it. (A POST, because every GET under /v1
  is held back until it is complete, app/core/http_cache.py.)

An answer is reported with
`POST /v1/notebook/conversations/{id}/lines/{seq}/report` (app/api/routes/notebook.py)."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import current_learner, only_if_on
from app.brain.llm import OpenAITextModel, text_model_for
from app.brain.repository import MemoryRepository, get_memory_repo
from app.brain.review import Jobs, get_jobs
from app.chat.answers import (
    Answering,
    Answers,
    Asked,
    Busy,
    TooMany,
    Writer,
    get_answers,
    marks_for,
)
from app.chat.models import Speaker
from app.chat.repository import ChatRepository, get_chats
from app.core.config import Settings, get_settings
from app.core.idempotency import Idem, KeyReused, fingerprint, idempotency_key
from app.learners.repository import LearnerRepository, get_learner_repo
from app.learners.schemas import Learner
from app.live.extras import Extras, get_extras
from app.notebook.repository import TurnRow
from app.notebook.schemas import Mark
from app.sessions.allowance import CallLog, get_call_log
from app.tutor.registry import TutorId

router = APIRouter(tags=["chat"], dependencies=[Depends(only_if_on("chat"))])

Me = Annotated[Learner, Depends(current_learner)]
Chats = Annotated[ChatRepository, Depends(get_chats)]

MAX_CHARS = 1000


def get_chat_model(settings: Annotated[Settings, Depends(get_settings)]) -> OpenAITextModel:
    return text_model_for(settings)


def get_writer(
    settings: Annotated[Settings, Depends(get_settings)],
    chats: Chats,
    learners: Annotated[LearnerRepository, Depends(get_learner_repo)],
    memories: Annotated[MemoryRepository, Depends(get_memory_repo)],
    calls: Annotated[CallLog, Depends(get_call_log)],
    model: Annotated[OpenAITextModel, Depends(get_chat_model)],
    extras: Annotated[Extras, Depends(get_extras)] = (),
) -> Writer:
    return Writer(settings, chats, learners, memories, calls, model, model, extras=extras)


Writes = Annotated[Writer, Depends(get_writer)]


class LineOut(BaseModel):
    conversation: UUID
    seq: int
    speaker: Speaker
    text: str
    at: datetime
    marks: list[Mark] = []
    reported: bool = False


class OpeningOut(BaseModel):
    key: str
    text: str


class ChatOut(BaseModel):
    tutor: TutorId
    lines: list[LineOut]
    # The tutor's first line while no conversation is open: shown, and its key sent
    # with the first message.
    opening: OpeningOut | None
    left: int
    max_chars: int = MAX_CHARS


@router.get("/me/chat")
async def chat(learner: Me, chats: Chats, writer: Writes) -> ChatOut:
    now = datetime.now(UTC)
    shown = await chats.shown(learner.id, learner.tutor)
    quiet = timedelta(hours=writer.settings.chat_quiet_hours)
    goes_on = shown.open and shown.lines[-1][1].at > now - quiet
    marks: dict[tuple[UUID, int], list[Mark]] = {}
    for session_id in dict.fromkeys(i for i, _ in shown.lines):
        mine = [TurnRow(x.seq, x.speaker, x.text) for i, x in shown.lines if i == session_id]
        written = {x.seq for x in mine if x.speaker == "learner"}
        found = [f for f in shown.findings if f.session_id == session_id
                 and f.turn_seq in written]
        for mark in marks_for(learner, mine, found):
            marks.setdefault((session_id, mark.turn_seq), []).append(mark)
    first = None if goes_on else await writer.opening(learner, now)
    return ChatOut(
        tutor=learner.tutor.id,
        lines=[LineOut(conversation=i, seq=x.seq, speaker=x.speaker, text=x.text, at=x.at,
                       marks=marks.get((i, x.seq), []), reported=(i, x.seq) in shown.reported)
               for i, x in shown.lines],
        opening=OpeningOut(key=first.key, text=first.text) if first else None,
        left=await writer.left(learner, now),
    )


class MessageIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                           max_length=MAX_CHARS)]
    # The key of the tutor's first line, if the page began with one.
    opening: Annotated[str, Field(max_length=20)] | None = None


@router.post("/me/chat/messages")
async def write(
    message: MessageIn, learner: Me, writer: Writes,
    key: Annotated[str | None, Depends(idempotency_key)],
    answers: Annotated[Answers, Depends(get_answers)],
    jobs: Annotated[Jobs, Depends(get_jobs)],
) -> StreamingResponse:
    if key is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "a message needs an Idempotency-Key")
    try:
        answering, new = answers.begin(learner.id, key)
    except Busy:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "another message is being answered") from None
    if new:
        # Whatever happens, this learner's place is free again afterwards.
        try:
            asked = Asked(message.text, Idem(learner.id, key, fingerprint(
                "POST", "/me/chat/messages", {"text": message.text})), message.opening)
            plan = await writer.prepare(learner, asked)
        except BaseException as e:
            answering.tell("error", again=True)
            answers.free(learner.id, answering)
            answering.close()
            if isinstance(e, TooMany):
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                    "today's messages are written") from None
            if isinstance(e, KeyReused):
                raise e.http() from None
            raise

        def stored() -> None:
            answers.free(learner.id, answering)

        async def work() -> None:
            try:
                await writer.answer(learner, plan, answering, stored)
            finally:
                stored()
                answering.close()

        jobs.spawn(work(), f"chat answer {learner.id}")
    return StreamingResponse(_events(answering), media_type="text/event-stream", headers={
        "Cache-Control": "no-store", "X-Accel-Buffering": "no"})


async def _events(answering: Answering) -> AsyncIterator[str]:
    async for event in answering.listen():
        yield f"event: {event.name}\ndata: {json.dumps(event.data, ensure_ascii=False)}\n\n"
