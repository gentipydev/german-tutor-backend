"""Content the app keeps (app/content/): what each set's version is, and the
topics themselves. Signed in as for /v1/me, but the same for everyone, so no
learner is looked up."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from app.content.topics import (
    ContentCache,
    CourseContent,
    TopicsContent,
    get_content_cache,
)
from app.core.security import AuthUser, auth_user
from app.grammar import cards as grammar_cards
from app.grammar.cards import GrammarContent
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
    return (await cache.topics(repo.content)).versions() | {
        grammar_cards.SET: grammar_cards.grammar().version}


@router.get("/content/manifest")
async def manifest(_: User, cache: Cache, repo: Repo) -> Manifest:
    """Each content set's version: the app fetches a set only when its
    version changed."""
    return Manifest(sets=await manifest_of(cache, repo))


@router.get("/content/topics")
async def topics_content(_: User, response: Response, cache: Cache,
                         repo: Repo, v: int = 1) -> TopicsContent | CourseContent:
    """The topics in order, steps included, with the version (also the
    ETag): the trainings alone (the set `topics`, for apps from before round
    2), with `?v=2` every format (the set `topics.v2`), both in the classic
    step kinds; with `?v=3` everything, the course's kinds and each unit's
    `course` too (the set `topics.v3`)."""
    snapshot = await cache.topics(repo.content)
    body = (snapshot.course if v >= 3 else snapshot.everything if v >= 2
            else snapshot.body)
    response.headers["ETag"] = f'"{body.version}"'
    response.headers["Cache-Control"] = CONTENT_CACHE_CONTROL
    return body


@router.get("/content/grammar")
async def grammar_content(_: User, response: Response) -> GrammarContent:
    """The grammar cards (the set `grammar`, the course): one per pattern of
    the catalog that counts from A1 or A2, with the version (also the
    ETag)."""
    body = grammar_cards.grammar()
    response.headers["ETag"] = f'"{body.version}"'
    response.headers["Cache-Control"] = CONTENT_CACHE_CONTROL
    return body
