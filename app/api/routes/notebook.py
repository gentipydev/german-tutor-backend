"""The learner's notebook (NOTEBOOK_HANDOFF.md): read-only views of what Nico's
Brain wrote. Signed in as for /v1/me; each learner reads only their own."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.api.deps import current_learner, only_if_on
from app.api.routes.content import Can, CardCache, Cards, Later
from app.brain.mastery import rule_for
from app.chat.models import Reason
from app.chat.repository import ChatRepository, get_chats
from app.content.topics import ContentCache, follows_path, get_content_cache
from app.core.config import Settings, get_settings
from app.core.course import BEGINNERS, goes_out
from app.course_state.repository import CourseStateRepository, get_course_state
from app.learners.schemas import Learner
from app.notebook import rules
from app.notebook.repository import NotebookRepository, get_notebook_repo
from app.notebook.schemas import (
    ConversationDetail,
    ConversationPage,
    NotebookOverview,
    Practice,
    WordPage,
)
from app.topics.repository import TopicRepository, get_topic_repo

router = APIRouter(tags=["notebook"])

Me = Annotated[Learner, Depends(current_learner)]
Repo = Annotated[NotebookRepository, Depends(get_notebook_repo)]


async def what_it_takes(
    learner: Me, can: Can, more: Later, grammar: CardCache, cards: Cards,
    settings: Annotated[Settings, Depends(get_settings)],
) -> rules.Learning | None:
    """What "mastered" takes, for an app that follows the grammar path and a learner whose
    rules are learnt (what they have practised isn't in it yet). None: the old count."""
    rule = rule_for(settings, learner)
    if rule is None or not follows_path(can) or not goes_out(learner.level, more):
        return None
    if learner.level in BEGINNERS:
        return rules.Learning(rule)
    return rules.Learning(rule, pages=(await grammar.cards(cards.cards)).keys(more))


WhatItTakes = Annotated[rules.Learning | None, Depends(what_it_takes)]


async def learning(
    learner: Me, takes: WhatItTakes,
    state: Annotated[CourseStateRepository, Depends(get_course_state)],
) -> rules.Learning | None:
    """The same, with what they have practised of each rule."""
    return takes and replace(takes, practised=await state.rules(learner.id))


Learning = Annotated[rules.Learning | None, Depends(learning)]


def _cursor(before: str | None, id_type: type[int] | type[UUID]) -> tuple | None:
    if before is None:
        return None
    try:
        return rules.decode_cursor(before, id_type)
    except rules.BadCursor:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "bad cursor") from None


@router.get("/notebook")
async def overview(learner: Me, repo: Repo, learning: Learning) -> NotebookOverview:
    """A recap of the last conversation, a few numbers, and what's next."""
    now = datetime.now(UTC)
    return rules.overview_of(await repo.overview(learner.id, now), learner.level, now,
                             learner.display_name, learning)


@router.get("/notebook/words")
async def words(
    learner: Me,
    repo: Repo,
    cache: Annotated[ContentCache, Depends(get_content_cache)],
    topics: Annotated[TopicRepository, Depends(get_topic_repo)],
    saved: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    before: str | None = None,
) -> WordPage:
    """Every word the tutor taught, was asked about or was asked to keep, and
    the words of the topics the learner finished, newest first; `saved=true`
    for only the kept ones. A word that belongs to a topic names it."""
    data = await repo.words(learner.id, saved_only=saved, limit=limit,
                            before=_cursor(before, int))
    titles: dict[str, str] = {}
    if any(w.topic_id for w in data.rows):
        titles = {t.id: t.title_de for t in (await cache.topics(topics.content)).topics}
    return rules.words_page(data, limit, titles)


@router.get("/notebook/practice")
async def practice(learner: Me, repo: Repo, learning: Learning) -> Practice:
    """The patterns that keep coming up, in three groups."""
    now = datetime.now(UTC)
    return rules.practice_of(await repo.mistakes(learner.id), learner.level, now, learning)


@router.get("/notebook/conversations")
async def conversations(
    learner: Me,
    repo: Repo,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    before: str | None = None,
) -> ConversationPage:
    """Past conversations, newest first."""
    now = datetime.now(UTC)
    data = await repo.conversations(learner.id, limit=limit, before=_cursor(before, UUID))
    return rules.conversations_page(data, learner.level, limit, now)


@router.get("/notebook/conversations/{session_id}")
async def conversation(session_id: UUID, learner: Me, repo: Repo) -> ConversationDetail:
    """One conversation: its recap, what was said, the corrections the review
    kept and the words. Someone else's is not found, like one that isn't."""
    data = await repo.conversation(learner.id, session_id)
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    return rules.conversation_of(data, learner.level, datetime.now(UTC))


class Report(BaseModel):
    reason: Reason


@router.post("/notebook/conversations/{session_id}/lines/{seq}/report",
             status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(only_if_on("chat"))])
async def report(session_id: UUID, seq: int, body: Report, learner: Me,
                 chats: Annotated[ChatRepository, Depends(get_chats)]) -> None:
    """The learner reports something the tutor said or wrote ("Antwort melden")."""
    if not await chats.report(learner.id, session_id, seq, body.reason):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such answer")
