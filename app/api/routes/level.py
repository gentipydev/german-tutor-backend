"""Another level, suggested to the learner (app/level_offer/). It comes with the start-up
call; this says it again, for the moment after a talk's review. The answer goes with
`PATCH /v1/me`: `preferences.level_offer` names the suggestion, and with a yes come
`level` and `"level_source": "tutor"`."""

import asyncio
import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import current_learner, only_if_on
from app.learners.schemas import Learner, LevelOffer
from app.level_offer.rules import offer_for
from app.level_offer.talks import LevelTalks, get_level_talks

log = logging.getLogger(__name__)
router = APIRouter(tags=["level"], dependencies=[Depends(only_if_on("level"))])

Talks = Annotated[LevelTalks, Depends(get_level_talks)]
# The start-up call waits no longer for it (seconds): then it comes with the next one.
PATIENCE = 0.5


class LevelOfferOut(BaseModel):
    offer: LevelOffer | None  # null: none


async def current_offer(learner: Learner, talks: LevelTalks) -> LevelOffer | None:
    now = datetime.now(UTC)
    return offer_for(learner, await talks.last(learner, now), now)


async def offer_at_start(learner: Learner, talks: LevelTalks) -> LevelOffer | None:
    """The same for the start-up call, which never fails because of it."""
    try:
        return await asyncio.wait_for(current_offer(learner, talks), PATIENCE)
    except Exception:
        log.warning("no level is suggested: the talks could not be read", exc_info=True)
        return None


@router.get("/me/level-offer")
async def my_level_offer(
    learner: Annotated[Learner, Depends(current_learner)], talks: Talks,
) -> LevelOfferOut:
    return LevelOfferOut(offer=await current_offer(learner, talks))
