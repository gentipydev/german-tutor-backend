"""Content the app keeps (app/content/): what each set's version is, and the
topics themselves. Signed in as for /v1/me, but the same for everyone, so no
learner is looked up."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from app.content.topics import SET, ContentCache, TopicsContent, get_content_cache
from app.core.security import AuthUser, auth_user
from app.topics.repository import TopicRepository, get_topic_repo

router = APIRouter(tags=["content"])

User = Annotated[AuthUser, Depends(auth_user)]
Cache = Annotated[ContentCache, Depends(get_content_cache)]
Repo = Annotated[TopicRepository, Depends(get_topic_repo)]

# Versioned content may be kept an hour without asking again; the app asks
# the manifest instead.
CONTENT_CACHE_CONTROL = "private, max-age=3600"


class Manifest(BaseModel):
    sets: dict[str, str]  # each content set's version


async def manifest_of(cache: ContentCache, repo: TopicRepository) -> dict[str, str]:
    return {SET: (await cache.topics(repo.content)).version}


@router.get("/content/manifest")
async def manifest(_: User, cache: Cache, repo: Repo) -> Manifest:
    """Each content set's version: the app fetches a set only when its
    version changed."""
    return Manifest(sets=await manifest_of(cache, repo))


@router.get("/content/topics")
async def topics_content(_: User, response: Response, cache: Cache,
                         repo: Repo) -> TopicsContent:
    """Every topic in order, steps included, with the version (also the
    ETag)."""
    snapshot = await cache.topics(repo.content)
    response.headers["ETag"] = f'"{snapshot.version}"'
    response.headers["Cache-Control"] = CONTENT_CACHE_CONTROL
    return snapshot.body
