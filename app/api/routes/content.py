"""Content the app keeps (app/content/): what each set's version is, and the
topics themselves. Signed in as for /v1/me, but the same for everyone, so no
learner is looked up."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.content.topics import (
    HEADER,
    Capability,
    ContentCache,
    CourseContent,
    TopicsContent,
    capability,
    follows_path,
    get_content_cache,
)
from app.core.config import Settings, get_settings
from app.core.course import NO_MORE, More, more_for
from app.core.security import AuthUser, auth_user
from app.grammar import cards as grammar_cards
from app.grammar import path as grammar_path
from app.grammar.cards import (
    GrammarCache,
    GrammarContent,
    GrammarRepository,
    get_grammar_cache,
    get_grammar_repo,
)
from app.topics.repository import TopicRepository, get_topic_repo

router = APIRouter(tags=["content"])

User = Annotated[AuthUser, Depends(auth_user)]
Cache = Annotated[ContentCache, Depends(get_content_cache)]
Repo = Annotated[TopicRepository, Depends(get_topic_repo)]
Cards = Annotated[GrammarRepository, Depends(get_grammar_repo)]
CardCache = Annotated[GrammarCache, Depends(get_grammar_cache)]

# Versioned content may be kept an hour without asking again; the app asks
# the manifest instead.
CONTENT_CACHE_CONTROL = "private, max-age=3600"


def drawn_by(x_pieces: Annotated[str | None, Header()] = None) -> Capability | None:
    """What the app says it can draw (`X-Pieces`); None: an app from before
    the piece catalog, which gets every set as it always did."""
    return capability(x_pieces)


Can = Annotated[Capability | None, Depends(drawn_by)]


def course_after_a2(can: Can, settings: Annotated[Settings, Depends(get_settings)]) -> More:
    """The levels after A2 whose course this app gets (app/core/course.py)."""
    return more_for(settings, can)


Later = Annotated[More, Depends(course_after_a2)]


def _headers(response: Response, version: str) -> None:
    response.headers["ETag"] = f'"{version}"'
    response.headers["Cache-Control"] = CONTENT_CACHE_CONTROL
    # The same URL answers differently by what the app can draw.
    response.headers["Vary"] = HEADER


class Manifest(BaseModel):
    sets: dict[str, str]  # each content set's version


async def manifest_of(cache: ContentCache, repo: TopicRepository, grammar: GrammarCache,
                      cards: GrammarRepository, can: Capability | None = None,
                      more: More = NO_MORE) -> dict[str, str]:
    snapshot = await cache.topics(repo.content)
    sets = snapshot.versions() if can is None else snapshot.versions_for(can, more)
    known = await grammar.cards(cards.cards)
    if can is None:
        return sets | {grammar_cards.SET: known.version}
    sets |= {grammar_cards.SET: known.for_app(can, 1, more)["version"],
             grammar_cards.SET_V2: known.for_app(can, 2, more)["version"]}
    if follows_path(can):
        sets[grammar_path.SET] = grammar_path.path_of(snapshot.live, known.keys(more),
                                                      more=more)["version"]
    return sets


@router.get("/content/manifest")
async def manifest(_: User, response: Response, cache: Cache, repo: Repo,
                   grammar: CardCache, cards: Cards, can: Can, more: Later) -> Manifest:
    """Each content set's version: the app fetches a set only when its
    version changed. With `X-Pieces`: the versions of the sets as that app
    gets them."""
    response.headers["Vary"] = HEADER
    return Manifest(sets=await manifest_of(cache, repo, grammar, cards, can, more))


@router.get("/content/topics")
async def topics_content(_: User, response: Response, cache: Cache, repo: Repo, can: Can,
                         more: Later, v: int = 1) -> TopicsContent | CourseContent:
    """The topics in order, steps included, with the version (also the
    ETag): the trainings alone (the set `topics`, for apps from before round
    2), with `?v=2` every format (the set `topics.v2`), both in the classic
    step kinds; with `?v=3` everything, the course's kinds and each unit's
    `course` too (the set `topics.v3`).

    With `X-Pieces` (what the app can draw): the same set with only the
    pieces it draws, each step with its piece's `id`, `type`, `v` and `rev`,
    each topic with its `rev` (app/content/topics.py)."""
    snapshot = await cache.topics(repo.content)
    if can is not None:
        found = snapshot.for_app(can, v, more)
        answer = JSONResponse(found)
        _headers(answer, found["version"])
        return answer
    body = (snapshot.course if v >= 3 else snapshot.everything if v >= 2
            else snapshot.body)
    _headers(response, body.version)
    return body


@router.get("/content/grammar")
async def grammar_content(_: User, response: Response, grammar: CardCache, cards: Cards,
                          can: Can, more: Later, v: int = 1) -> GrammarContent:
    """The grammar cards (the set `grammar`, the course): one per pattern of
    the catalog that is learnt at A0 to A2, and after that for an app that gets more
    of the course (`Later`), with the version (also the ETag).

    With `X-Pieces`: only the cards the app can draw whole, each with its
    `rev` and each example and exercise with its piece's `id`, `type`, `v`
    and `rev`; and with `?v=2` the set `grammar.v2`: each card's scene, what
    the rule does in each exercise, and what there is to practise
    (app/grammar/cards.py)."""
    known = await grammar.cards(cards.cards)
    if can is not None:
        found = known.for_app(can, v, more)
        answer = JSONResponse(found)
        _headers(answer, found["version"])
        return answer
    _headers(response, known.version)
    return known.body


@router.get("/content/path")
async def path_content(_: User, cache: Cache, repo: Repo, grammar: CardCache,
                       cards: Cards, more: Later) -> JSONResponse:
    """The set `grammar.path`: the course's rules in the order they are
    learnt, each with its unit and the rules it needs first, and which rule
    each exercise of a unit tests (app/grammar/path.py), with its version
    (also the ETag)."""
    known = await grammar.cards(cards.cards)
    found = grammar_path.path_of((await cache.topics(repo.content)).live, known.keys(more),
                                 more=more)
    answer = JSONResponse(found)
    _headers(answer, found["version"])
    return answer
