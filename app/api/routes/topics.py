"""Topic trainings: the topics, one topic's steps, a finished training's
score, and "Merken" for a topic's word. Signed in as for /v1/me; a learner
only ever reads and writes their own results and words.

The app keeps the topics themselves (GET /v1/content/topics, versioned) and
asks for the learner's own part in one call (GET /v1/me/topics). GET
/v1/topics and /v1/topics/{id} stay as they were, for older apps: the list
holds the trainings alone, the formats those apps can show."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from app.api.deps import current_learner
from app.brain.repository import MemoryRepository, NewWord, get_memory_repo
from app.content.topics import FORMATS_V1, ContentCache, get_content_cache
from app.core.idempotency import Idem, KeyProblem, fingerprint, idempotency_key
from app.learners.schemas import Learner
from app.notebook.rules import HELP_LEVELS
from app.topics.repository import Found, TopicRepository, get_topic_repo, word_key
from app.topics.schemas import (
    Progress,
    ProgressIn,
    ProgressOut,
    SaveWordIn,
    SaveWordOut,
    TopicContent,
    TopicDetail,
    TopicList,
    TopicSummary,
)

router = APIRouter(tags=["topics"])

Me = Annotated[Learner, Depends(current_learner)]
Repo = Annotated[TopicRepository, Depends(get_topic_repo)]
Memory = Annotated[MemoryRepository, Depends(get_memory_repo)]
Cache = Annotated[ContentCache, Depends(get_content_cache)]
Key = Annotated[str | None, Depends(idempotency_key)]

_ID = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


class TopicState(BaseModel):
    id: str
    progress: Progress | None  # theirs; null until they finish it once
    saved: list[str]  # its words and expressions they have kept in their notebook


class MyTopics(BaseModel):
    help: bool  # English help lines, for A0 and A1 only
    topics: list[TopicState]  # every topic, in order


def _summary(topic: TopicContent, progress: Progress | None) -> dict:
    return {
        "id": topic.id, "level": topic.level, "format": topic.format,
        "title_de": topic.title_de,
        "title_en": topic.title_en, "blurb_de": topic.blurb_de,
        "blurb_en": topic.blurb_en, "drawing": topic.drawing, "minutes": topic.minutes,
        "step_count": len(topic.steps), "questions": topic.questions,
        "progress": progress,
    }


async def _found(repo: TopicRepository, learner: Learner, topic_id: str) -> Found:
    """The topic, or 404: an id that can't be one is simply not found."""
    found = await repo.topic(learner.id, topic_id) if _ID.match(topic_id) else None
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    return found


async def _content(cache: ContentCache, repo: TopicRepository, topic_id: str) -> TopicContent:
    """The topic's content (cached), or 404: all a write needs to check."""
    topic = (await cache.topics(repo.content)).by_id.get(topic_id) if _ID.match(topic_id) else None
    if topic is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    return topic


def _idem(learner: Learner, key: str | None, request: Request, body: BaseModel) -> Idem | None:
    if key is None:
        return None
    return Idem(learner.id, key,
                fingerprint(request.method, request.url.path, body.model_dump(mode="json")))


@router.get("/topics")
async def list_topics(learner: Me, repo: Repo) -> TopicList:
    """The trainings in order (what the apps reading this route can show),
    each with the learner's best and last result."""
    return TopicList(
        help=learner.level in HELP_LEVELS,
        topics=[TopicSummary(**_summary(t, p)) for t, p in await repo.topics(learner.id)
                if t.format in FORMATS_V1],
    )


@router.get("/me/topics")
async def my_topics(learner: Me, repo: Repo, cache: Cache) -> MyTopics:
    """The learner's own part of every topic, in one call: their results and
    the words they have kept, and whether they get the English help."""
    snapshot = await cache.topics(repo.content)
    progress, kept = await repo.mine(learner.id, snapshot.words())
    return MyTopics(
        help=learner.level in HELP_LEVELS,
        topics=[TopicState(id=t.id, progress=progress.get(t.id),
                           saved=[w.de for w in t.keepable if word_key(w) in kept])
                for t in snapshot.topics],
    )


@router.get("/topics/{topic_id}")
async def read_topic(topic_id: str, learner: Me, repo: Repo) -> TopicDetail:
    """One topic: its steps in order, the learner's results and the words of it
    they have kept in their notebook."""
    found = await _found(repo, learner, topic_id)
    return TopicDetail(
        **_summary(found.topic, found.progress),
        help=learner.level in HELP_LEVELS,
        steps=found.topic.steps,
        saved=[w.de for w in found.topic.keepable if w.de in found.saved],
    )


@router.post("/topics/{topic_id}/progress")
async def finish_topic(topic_id: str, body: ProgressIn, learner: Me, repo: Repo,
                       cache: Cache, request: Request, key: Key) -> ProgressOut:
    """The learner finished the topic: `correct` of its `total` questions
    (exactly the topic's). Their best stays unless this is better. With an
    `Idempotency-Key`, a repeated request counts once and gets the same
    answer."""
    topic = await _content(cache, repo, topic_id)
    if body.total != topic.questions or body.correct > body.total:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"total must be {topic.questions}, correct at most total",
        )
    try:
        folded = await repo.finish(learner.id, topic_id, body.correct, body.total,
                                   idem=_idem(learner, key, request, body))
    except KeyProblem as e:
        raise e.http() from None
    return ProgressOut(progress=folded.progress, improved=folded.improved,
                       first=folded.first)


@router.post("/topics/{topic_id}/words")
async def keep_word(topic_id: str, body: SaveWordIn, learner: Me, repo: Repo,
                    memory: Memory, cache: Cache, request: Request,
                    key: Key) -> SaveWordOut:
    """"Merken": one of the topic's words or expressions into the learner's
    notebook, as their tutor keeps a word they ask him to remember
    (`save_word`): its article and meaning from the topic (an expression as
    a phrase). Kept already: said so, nothing changes. With an
    `Idempotency-Key`, a repeated request gets the same answer."""
    topic = await _content(cache, repo, topic_id)
    word = next((w for w in topic.keepable if w.de == body.lemma), None)
    if word is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "not one of this topic's words or expressions")
    try:
        result = await memory.save_word(
            learner.id, None,
            NewWord(word.de, pos=word.pos, article=word.article, gloss=word.en[:80]),
            idem=_idem(learner, key, request, body),
        )
    except KeyProblem as e:
        raise e.http() from None
    return SaveWordOut(status=result.status, saved_at=result.since)
