"""One start-up call: what the app's first screens need, in one round trip.
The learner (created on first sign-in, as GET /v1/me does), who teaches them,
and each content set's version. The server's clock is in the `Date` header."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import current_learner
from app.api.routes.content import manifest_of
from app.api.routes.me import Me, me_of
from app.content.topics import ContentCache, get_content_cache
from app.core.security import AuthUser, auth_user
from app.learners.schemas import Learner
from app.topics.repository import TopicRepository, get_topic_repo
from app.tutor.registry import TutorId

router = APIRouter(tags=["bootstrap"])


class Bootstrap(BaseModel):
    me: Me
    # Who teaches them: their choice; null before they chose (Nico).
    tutor: TutorId | None
    # Each content set's version (as GET /v1/content/manifest).
    content: dict[str, str]


@router.get("/bootstrap")
async def bootstrap(
    user: Annotated[AuthUser, Depends(auth_user)],
    learner: Annotated[Learner, Depends(current_learner)],
    cache: Annotated[ContentCache, Depends(get_content_cache)],
    repo: Annotated[TopicRepository, Depends(get_topic_repo)],
) -> Bootstrap:
    """The learner, their tutor and the content versions."""
    return Bootstrap(me=me_of(learner, user), tutor=learner.preferences.tutor,
                     content=await manifest_of(cache, repo))
