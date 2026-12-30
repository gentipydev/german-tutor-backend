"""Say it again (app/say_again/): the learner's own sentences of one
conversation, corrected, with the tutor's voice. Signed in as for /v1/me;
another learner's conversation simply has none."""

import base64
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.deps import current_learner
from app.brain.review import Jobs, get_jobs
from app.learners.schemas import Learner
from app.say_again.repository import Kept
from app.say_again.service import Reader, Sentences, read_aloud
from app.say_again.sound import RATE

router = APIRouter(tags=["say again"], prefix="/notebook/conversations/{session_id}/say-again")

Me = Annotated[Learner, Depends(current_learner)]


class Clip(BaseModel):
    codec: Literal["ima-adpcm"] = "ima-adpcm"  # app/say_again/sound.py
    rate: int = RATE
    samples: int
    data: str  # base64


class SentenceOut(BaseModel):
    ord: int
    said: str
    sentence: str
    # coming: ask again in a moment; none: the app leaves the sentence out (one
    # from before 2026-12-28 has the phone's own voice read it).
    voice: Literal["coming", "ready", "none"]
    clip: Clip | None = None


class SayAgain(BaseModel):
    sentences: list[SentenceOut]


def _out(k: Kept) -> SentenceOut:
    clip = None
    if k.clip is not None and k.clip_samples is not None:
        clip = Clip(samples=k.clip_samples, data=base64.b64encode(k.clip).decode())
    return SentenceOut(ord=k.ord, said=k.said, sentence=k.sentence, voice=k.voice or "none",
                       clip=clip)


@router.get("")
async def sentences(session_id: UUID, learner: Me, repo: Sentences) -> SayAgain:
    """The sentences as they are now."""
    return SayAgain(sentences=[_out(k) for k in await repo.of(learner.id, session_id)])


@router.post("")
async def ask(session_id: UUID, learner: Me, repo: Sentences, voice: Reader,
              jobs: Annotated[Jobs, Depends(get_jobs)]) -> SayAgain:
    """The same, and the tutor starts to read them if nobody has asked yet."""
    if voice is not None:
        reading = await repo.claim(learner.id, session_id)
        if reading is not None:
            jobs.spawn(read_aloud(session_id, reading, repo, voice), f"say again {session_id}")
    return await sentences(session_id, learner, repo)


@router.post("/{ord}/practised", status_code=status.HTTP_204_NO_CONTENT)
async def practised(session_id: UUID, ord: int, learner: Me, repo: Sentences) -> None:
    """They said it again: the next conversation may bring it back."""
    if not await repo.practised(learner.id, session_id, ord):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such sentence")
