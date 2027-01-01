"""The learner's course state (the course, phase 4): `GET /v1/me/course`
(their review cards and grammar marks, their days of practice, the
notebook's words and patterns to review), and the phone's changes:
`POST /v1/me/course/cards` (the latest edit of each card wins) and
`POST /v1/me/course/days` (each day's greatest count wins). Both writes are
idempotent by their rules, so a resend changes nothing; the outbox's
Idempotency-Key isn't needed."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import current_learner
from app.api.routes.notebook import WhatItTakes
from app.course_state.repository import CourseStateRepository, get_course_state, since_for
from app.course_state.schemas import CardsIn, CardsOut, CourseState, DaysIn, DaysOut
from app.grammar.practice import rules_of
from app.learners.schemas import Learner
from app.notebook.repository import NotebookRepository, get_notebook_repo
from app.notebook.rules import practice_of

router = APIRouter(tags=["course"])

Me = Annotated[Learner, Depends(current_learner)]
Repo = Annotated[CourseStateRepository, Depends(get_course_state)]
Notebook = Annotated[NotebookRepository, Depends(get_notebook_repo)]


@router.get("/me/course")
async def my_course(learner: Me, repo: Repo, notebook: Notebook,
                    takes: WhatItTakes) -> CourseState:
    """Their cards and days as last sent, the notebook's words the tutor
    taught or they asked about (newest first), and the patterns being
    practised or getting better, as the notebook's Üben shows them."""
    now = datetime.now(UTC)
    cards = await repo.cards(learner.id)
    learning = takes and replace(takes, practised=rules_of((c.key, c.state) for c in cards))
    practice = practice_of(await notebook.mistakes(learner.id), learner.level, now, learning)
    return CourseState(
        cards=cards,
        days=await repo.days(learner.id, since_for(now.date())),
        words=await repo.words(learner.id),
        patterns=practice.practising + practice.improving,
    )


@router.post("/me/course/cards")
async def store_cards(body: CardsIn, learner: Me, repo: Repo) -> CardsOut:
    """Cards as the phone has them now: each kept unless what is kept was
    edited later. An edit time in the future counts as now."""
    now = datetime.now(UTC)
    cards = [c.model_copy(update={"edited_at": min(_aware(c.edited_at), now)})
             for c in body.cards]
    return CardsOut(stored=await repo.store_cards(learner.id, cards))


@router.post("/me/course/days")
async def store_days(body: DaysIn, learner: Me, repo: Repo) -> DaysOut:
    """Days of practice as the phone counted them: each count only grows. A
    day after tomorrow (by UTC: the learner's day may be ahead) or older than
    what is sent back is left out."""
    today = datetime.now(UTC).date()
    days = [d for d in body.days if since_for(today) <= d.day <= today + timedelta(days=1)]
    return DaysOut(stored=await repo.store_days(learner.id, days) if days else 0)


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo is not None else at.replace(tzinfo=UTC)



