"""What the tutor knows about the learner's life ("Was Nico weiß"): they see
every line of it, and delete what they like. Another learner's fact is as
unknown as none."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.deps import current_learner, only_if_on
from app.facts.repository import FactRepository, get_facts
from app.learners.schemas import Learner

router = APIRouter(tags=["facts"], dependencies=[Depends(only_if_on("facts"))])

Me = Annotated[Learner, Depends(current_learner)]
Facts = Annotated[FactRepository, Depends(get_facts)]


class FactOut(BaseModel):
    id: UUID
    kind: str
    text_de: str
    happens_at: datetime | None
    # Only the day is known: the app shows no time.
    day_only: bool
    # When it is forgotten by itself.
    expires_at: datetime


class FactsOut(BaseModel):
    facts: list[FactOut]


@router.get("/me/facts")
async def my_facts(learner: Me, facts: Facts) -> FactsOut:
    return FactsOut(facts=[
        FactOut(id=f.id, kind=f.kind, text_de=f.text_de, happens_at=f.happens_at,
                day_only=f.day_only, expires_at=f.expires_at)
        for f in await facts.of(learner.id, datetime.now(UTC))])


@router.delete("/me/facts/{fact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def forget_fact(fact_id: UUID, learner: Me, facts: Facts) -> None:
    if not await facts.delete(learner.id, fact_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such fact")
