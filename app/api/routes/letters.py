"""The exam letter (app/letters/): one task of two, 30 minutes, and the result by the
exam's own criteria.

- `GET /v1/me/letters`: the two tasks to choose from, how many letters are left, and the
  learner's letters, the newest first.
- `POST /v1/me/letters`: hands one in. It is marked afterwards, which takes about half a
  minute; until then its status is "waiting" or "marking". It needs an
  `Idempotency-Key`: a letter counts once, however often the phone sends it.
- `GET /v1/me/letters/{id}`: one with its result.
- `POST /v1/me/letters/{id}/again`: one that couldn't be marked, once more."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, StringConstraints

from app.api.deps import current_learner, only_if_on
from app.brain.llm import TextModel, text_model_for
from app.brain.review import Jobs, get_jobs
from app.core.config import Settings, get_settings
from app.core.idempotency import Idem, KeyProblem, fingerprint, idempotency_key
from app.grammar.cards import (
    GrammarCache,
    GrammarRepository,
    get_grammar_cache,
    get_grammar_repo,
)
from app.learners.schemas import Learner
from app.letters.desk import Desk
from app.letters.marking import A2_FROM, B1_FROM, TaskPoint
from app.letters.models import Letter, Status
from app.letters.repository import (
    MAX_ATTEMPTS,
    LetterRepository,
    NewLetter,
    NoneLeft,
    get_letters,
    utc_now,
)
from app.letters.rights import letters_of
from app.exam.sheet import ExamSheet, points_of
from app.letters.tasks import MINUTES, LetterTask, offered, task_of
from app.notebook.schemas import Mark

router = APIRouter(tags=["letters"], dependencies=[Depends(only_if_on("letters"))])

Me = Annotated[Learner, Depends(current_learner)]
Letters = Annotated[LetterRepository, Depends(get_letters)]
Config = Annotated[Settings, Depends(get_settings)]

MIN_WORDS, MAX_CHARS = 10, 3000


def get_letter_model(settings: Config) -> TextModel:
    return text_model_for(settings)


def get_desk(
    settings: Config, letters: Letters,
    model: Annotated[TextModel, Depends(get_letter_model)],
    jobs: Annotated[Jobs, Depends(get_jobs)],
    grammar: Annotated[GrammarRepository, Depends(get_grammar_repo)],
    cards: Annotated[GrammarCache, Depends(get_grammar_cache)],
) -> Desk:
    return Desk(settings, letters, model, jobs, grammar, cards)


Marking = Annotated[Desk, Depends(get_desk)]


class TaskOut(BaseModel):
    id: str
    to: str
    situation: str
    write: str
    points: list[str]


class LetterBrief(BaseModel):
    id: UUID
    to: str
    status: Status
    handed_in_at: datetime
    points: float | None = None
    roughly: str | None = None


class LetterOut(LetterBrief):
    task: TaskOut | None
    text: str  # empty once it is forgotten
    seconds: int
    again: bool  # it couldn't be marked, and may be tried once more
    sheet: ExamSheet | None = None
    task_points: list[TaskPoint] = []
    marks: list[Mark] = []


class LettersOut(BaseModel):
    tasks: list[TaskOut]
    left: int
    letters: list[LetterBrief]
    minutes: int = MINUTES
    min_words: int = MIN_WORDS
    max_chars: int = MAX_CHARS
    most: int = 20
    b1_from: int = B1_FROM
    a2_from: int = A2_FROM


def _task(task: LetterTask | None) -> TaskOut | None:
    return TaskOut(**task.model_dump(exclude={"set"})) if task else None


def _brief(x: Letter) -> dict:
    task = task_of(x.task)
    sheet = ExamSheet.model_validate(x.sheet) if x.sheet and x.status == "marked" else None
    return {"id": x.id, "to": task.to if task else "", "status": x.status,
            "handed_in_at": x.handed_in_at, "points": points_of(sheet) if sheet else None,
            "roughly": sheet.roughly if sheet else None, "sheet": sheet}


def _whole(x: Letter) -> LetterOut:
    again = x.status == "failed" and bool(x.body) and x.attempts < MAX_ATTEMPTS
    return LetterOut(**_brief(x), task=_task(task_of(x.task)), text=x.body,
                     seconds=x.seconds, again=again,
                     task_points=x.points if x.status == "marked" else [],
                     marks=x.marks if x.status == "marked" else [])


@router.get("/me/letters")
async def letters(learner: Me, repo: Letters, settings: Config) -> LettersOut:
    mine = await repo.all(learner.id)
    used = sum(x.status != "failed" for x in mine)
    return LettersOut(
        tasks=[_task(t) for t in offered(x.task for x in mine)],
        left=max(0, await letters_of(settings, learner) - used),
        letters=[LetterBrief(**{k: v for k, v in _brief(x).items() if k != "sheet"})
                 for x in mine])


class LetterIn(BaseModel):
    task: Annotated[str, Field(max_length=40)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                           max_length=MAX_CHARS)]
    seconds: Annotated[int, Field(ge=0)]


@router.post("/me/letters", status_code=status.HTTP_202_ACCEPTED)
async def hand_in(
    letter: LetterIn, learner: Me, repo: Letters, settings: Config, desk: Marking,
    key: Annotated[str | None, Depends(idempotency_key)],
) -> LetterOut:
    if key is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "a letter needs an Idempotency-Key")
    if task_of(letter.task) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "no such task")
    if len(letter.text.split()) < MIN_WORDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "too short to be marked")
    seconds = min(letter.seconds, MINUTES * 60)
    idem = Idem(learner.id, key, fingerprint("POST", "/me/letters", {
        "task": letter.task, "text": letter.text}))
    try:
        kept, new = await repo.hand_in(
            learner.id, NewLetter(letter.task, letter.text, seconds), idem,
            await letters_of(settings, learner), utc_now())
    except NoneLeft:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, "no letter left") from None
    except KeyProblem as e:
        raise e.http() from None
    if new:
        desk.begin(kept.id, learner)
    return _whole(kept)


@router.get("/me/letters/{letter_id}")
async def letter(letter_id: UUID, learner: Me, repo: Letters) -> LetterOut:
    found = await repo.one(learner.id, letter_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return _whole(found)


@router.post("/me/letters/{letter_id}/again", status_code=status.HTTP_202_ACCEPTED)
async def again(letter_id: UUID, learner: Me, repo: Letters, desk: Marking) -> LetterOut:
    if await repo.again(learner.id, letter_id, utc_now()):
        desk.begin(letter_id, learner)
    found = await repo.one(learner.id, letter_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return _whole(found)
