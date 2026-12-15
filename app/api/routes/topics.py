"""Topic trainings: the topics, one topic's steps, a finished training's
score, and "Merken" for a topic's word. Signed in as for /v1/me; a learner
only ever reads and writes their own results and words."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import current_learner
from app.brain.repository import MemoryRepository, NewWord, get_memory_repo
from app.learners.schemas import Learner
from app.notebook.rules import HELP_LEVELS
from app.topics.repository import Found, TopicRepository, get_topic_repo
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

_ID = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


def _summary(topic: TopicContent, progress: Progress | None) -> dict:
    return {
        "id": topic.id, "level": topic.level, "title_de": topic.title_de,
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


@router.get("/topics")
async def list_topics(learner: Me, repo: Repo) -> TopicList:
    """Every topic in order, each with the learner's best and last result."""
    return TopicList(
        help=learner.level in HELP_LEVELS,
        topics=[TopicSummary(**_summary(t, p)) for t, p in await repo.topics(learner.id)],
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
        saved=[w.de for w in found.topic.words if w.de in found.saved],
    )


@router.post("/topics/{topic_id}/progress")
async def finish_topic(topic_id: str, body: ProgressIn, learner: Me,
                       repo: Repo) -> ProgressOut:
    """The learner finished the topic: `correct` of its `total` questions
    (exactly the topic's). Their best stays unless this is better."""
    found = await _found(repo, learner, topic_id)
    if body.total != found.topic.questions or body.correct > body.total:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"total must be {found.topic.questions}, correct at most total",
        )
    folded = await repo.finish(learner.id, topic_id, body.correct, body.total)
    return ProgressOut(progress=folded.progress, improved=folded.improved,
                       first=folded.first)


@router.post("/topics/{topic_id}/words")
async def keep_word(topic_id: str, body: SaveWordIn, learner: Me, repo: Repo,
                    memory: Memory) -> SaveWordOut:
    """"Merken": one of the topic's words into the learner's notebook, as
    their tutor keeps a word they ask him to remember (`save_word`): its
    article and meaning from the topic. Kept already: said so, nothing
    changes."""
    found = await _found(repo, learner, topic_id)
    word = next((w for w in found.topic.words if w.de == body.lemma), None)
    if word is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not one of this topic's words")
    result = await memory.save_word(
        learner.id, None,
        NewWord(word.de, pos=word.pos, article=word.article, gloss=word.en[:80]),
    )
    return SaveWordOut(status=result.status, saved_at=result.since)
