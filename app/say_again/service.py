"""Has a conversation's sentences read by the tutor's voice, in the
background. It costs a little (GPT-Live's seconds), so it starts only when an
app asks for the sentences, and at most twice for one conversation."""

import asyncio
import logging
from typing import Annotated
from uuid import UUID

from fastapi import Depends

from app.core.config import Settings, get_settings
from app.say_again.repository import Kept, Reading, SentenceRepository, get_sentences
from app.say_again.sound import pack
from app.say_again.voice import OpenAIVoice, Voice

log = logging.getLogger(__name__)


async def read_aloud(session_id: UUID, reading: Reading, repo: SentenceRepository,
                     voice: Voice) -> None:
    """Every sentence ends ready or with no voice of the tutor's. Each is kept
    as soon as it was heard right; the others are still being read then."""
    left = {k.ord for k in reading.sentences}

    async def keep(k: Kept, pcm: bytes) -> None:
        try:
            if not await voice.heard_right(k.sentence, pcm):
                log.warning("say again: sentence %d of %s wasn't read as written", k.ord,
                            session_id)
                return
            await repo.read(session_id, k.ord, await asyncio.to_thread(pack, pcm),
                            len(pcm) // 2)
            left.discard(k.ord)
        except Exception:
            log.warning("say again: sentence %d of %s not kept", k.ord, session_id,
                        exc_info=True)

    async with asyncio.TaskGroup() as checks:
        try:
            async for i, pcm in voice.read(reading.tutor, reading.voice,
                                           [k.sentence for k in reading.sentences]):
                checks.create_task(keep(reading.sentences[i], pcm))
        except Exception:
            log.warning("say again: the sentences of %s weren't read", session_id,
                        exc_info=True)
    for ord in sorted(left):
        await repo.read(session_id, ord, None)


def get_voice(settings: Annotated[Settings, Depends(get_settings)]) -> Voice | None:
    """None with SAY_AGAIN_VOICE off: the phone's own voice reads them."""
    return OpenAIVoice(settings) if settings.say_again_voice else None


Sentences = Annotated[SentenceRepository, Depends(get_sentences)]
Reader = Annotated[Voice | None, Depends(get_voice)]
