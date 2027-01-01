"""One start-up call: what the app's first screens need, in one round trip.
The learner (created on first sign-in, as GET /v1/me does), who teaches them,
each content set's version, and the course's switches (which levels get the
course, which get the call limits). The server's clock is in the `Date`
header.

An app that sends `X-Pieces` (what it can draw: the piece catalog) gets the
content versions of the sets as it gets them, and `catalog`: the hash and
format of the catalog this server knows. An app that doesn't gets the answer
it always got. The same with `?can=chat,exam`: what of that this learner's app
may show (`features`)."""

import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.deps import current_learner
from app.api.routes.content import Can, CardCache, Cards, Later, manifest_of
from app.api.routes.level import Talks, offer_at_start
from app.api.routes.me import Me, me_of
from app.content.topics import HEADER, ContentCache, get_content_cache
from app.core.config import Settings, get_settings
from app.core.course import KNOWS, NO_MORE, More, levels_of
from app.core.features import is_on
from app.core.security import AuthUser, auth_user
from app.learners.schemas import CefrLevel, Learner, LevelOffer
from app.live.call import asked_for
from app.pieces.catalog import catalog
from app.sessions.allowance import Allowance, CallLog, allowance_for, get_call_log
from app.topics.repository import TopicRepository, get_topic_repo
from app.tutor.registry import TutorId

router = APIRouter(tags=["bootstrap"])
log = logging.getLogger(__name__)

# The catalog's hash before the course of B1 came into it. An app without that course goes
# on being told it: nothing it can draw has changed, and its answer stays the same bytes.
CATALOG_BEFORE_B1 = "01b8eec0522b5046"


class CourseSwitches(BaseModel):
    """Who gets what of the course (the server's settings COURSE_LEVELS and
    CALL_LIMIT_LEVELS). Both empty: the app as it was before the course, for
    everyone."""

    # The levels whose learners get Themen as a course and the tutor page
    # that opens on today's plan.
    levels: list[CefrLevel]
    # The levels whose live calls have a time limit and a weekly allowance.
    limit_levels: list[CefrLevel]


class Bootstrap(BaseModel):
    me: Me
    # Who teaches them: their choice; null before they chose (Nico).
    tutor: TutorId | None
    # Each content set's version (as GET /v1/content/manifest).
    content: dict[str, str]
    course: CourseSwitches
    # The week's live minutes (app/sessions/allowance.py): known before the
    # learner taps a Sprechzeit. Null when they couldn't be read.
    allowance: Allowance | None = None
    # What this learner's app may show beyond that, of what it said it can
    # (`?can=chat,exam`): a name that isn't here is switched off, or this server
    # doesn't have it. Left out for an app that didn't ask.
    features: list[str] | None = Field(None, exclude_if=lambda v: v is None)
    # Another level that fits them better, if there is one (app/level_offer/), for an
    # app that can ask about it.
    level_offer: LevelOffer | None = Field(None, exclude_if=lambda v: v is None)


def features_of(settings: Settings, can: str | None) -> list[str] | None:
    """`can`: what the app asked for; None: it is from before the first of them."""
    if can is None:
        return None
    return [name for name in sorted(asked_for(can)) if is_on(name, settings)]


def switches_of(settings: Settings, learner: Learner, more: More = NO_MORE) -> CourseSwitches:
    """`more`: the levels after A2 whose course this app gets. One it doesn't know isn't
    named to it: it would show that level's discussions as the course."""
    return CourseSwitches(
        levels=[level for level in levels_of(settings, learner.id)
                if level not in KNOWS or level in more],
        limit_levels=settings.call_limit_levels)


@router.get("/bootstrap")
async def bootstrap(
    user: Annotated[AuthUser, Depends(auth_user)],
    learner: Annotated[Learner, Depends(current_learner)],
    cache: Annotated[ContentCache, Depends(get_content_cache)],
    repo: Annotated[TopicRepository, Depends(get_topic_repo)],
    settings: Annotated[Settings, Depends(get_settings)],
    calls: Annotated[CallLog, Depends(get_call_log)],
    grammar: CardCache,
    cards: Cards,
    can: Can,
    more: Later,
    talks: Talks,
    shows: Annotated[str | None, Query(alias="can")] = None,
) -> Bootstrap:
    """The learner, their tutor, the content versions, the course's
    switches and the week's live minutes; with `X-Pieces`, the catalog too."""
    async def minutes() -> Allowance | None:
        try:
            return await allowance_for(settings, calls, learner)
        except Exception:  # the app then asks GET /v1/me/allowance later
            log.warning("could not read the learner's allowance", exc_info=True)
            return None

    features = features_of(settings, shows)
    offer = None
    if "level" in (features or ()):
        allowance, offer = await asyncio.gather(minutes(), offer_at_start(learner, talks))
    else:
        allowance = await minutes()
    body = Bootstrap(me=me_of(learner, user), tutor=learner.preferences.tutor,
                     content=await manifest_of(cache, repo, grammar, cards, can, more),
                     course=switches_of(settings, learner, more), allowance=allowance,
                     features=features, level_offer=offer)
    if can is None:
        return body
    known = catalog()
    return JSONResponse(body.model_dump(mode="json") | {
        "catalog": {"hash": known.hash if more else CATALOG_BEFORE_B1,
                    "format": known.index["format"]}},
        headers={"Vary": HEADER})
