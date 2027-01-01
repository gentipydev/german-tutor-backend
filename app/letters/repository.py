"""Letters in the database and (for tests) in memory.

- **Handed in once**, however often the phone sends it: with the write's idempotency key,
  which keeps only the letter's id.
- **Marked once.** `claim` takes a letter for marking and counts the try; `keep` writes the
  result only for the try that still holds it, and in the same transaction folds its
  mistakes into the learner's memory (`learner_mistakes`), where the review and the tutor
  find them.
- Every statement for a learner names them: nobody reads another's."""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import and_, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.brain.mastery import MasteryRule
from app.brain.memory import Example, PatternState, fold_patterns
from app.brain.models import LearnerMistakeRow
from app.brain.repository import learner_lock, pattern_upsert, state_of
from app.core.db import get_sessionmaker, read_only
from app.core.idempotency import Idem, InMemoryKeys, claim, remember
from app.learners.models import LearnerRow
from app.learners.schemas import Learner
from app.letters.marking import Marked
from app.letters.models import Letter, LetterRow

MAX_ATTEMPTS = 6  # tries to mark one letter, with those the learner asks for; then it failed
LEFT_BEHIND = timedelta(minutes=5)  # a marking takes less than this
SHOWN = 50


class NoneLeft(Exception):
    """The learner has no letter left."""


@dataclass(frozen=True)
class NewLetter:
    task: str
    body: str
    seconds: int


class LetterRepository(Protocol):
    async def hand_in(self, learner_id: UUID, new: NewLetter, idem: Idem, most: int,
                      now: datetime) -> tuple[Letter, bool]:
        """Keeps it, waiting to be marked, and whether it is new; the same key again:
        the letter it made. Raises NoneLeft if the learner already has `most` letters
        that are marked or being marked."""

    async def all(self, learner_id: UUID) -> list[Letter]:
        """The newest first."""

    async def one(self, learner_id: UUID, letter_id: UUID) -> Letter | None: ...

    async def again(self, learner_id: UUID, letter_id: UUID, now: datetime) -> bool:
        """One that couldn't be marked waits once more; whether it may."""

    async def claim(self, letter_id: UUID, now: datetime) -> Letter | None:
        """Takes one for marking: a waiting one, or one left behind."""

    async def keep(self, letter: Letter, rule: MasteryRule | None, marked: Marked,
                   now: datetime) -> bool:
        """The result; only if `letter` (as claimed) still holds the claim. `rule`:
        what it takes its writer to master a pattern (`mastery.rule_for`)."""

    async def give_back(self, letter: Letter, status: str, now: datetime) -> None:
        """It wasn't marked: "failed", or "waiting" for the next server."""

    async def left_behind(self, now: datetime) -> list[tuple[UUID, Learner]]:
        """Letters (and whose) that a stopped server didn't finish. One without a try left
        is given up here: "failed", so it costs nothing and is forgotten in its time."""


# ---- Statements -----------------------------------------------------------------------

def counted_statement(learner_id: UUID):
    r = LetterRow
    return (select(func.count()).select_from(r)
            .where(r.learner_id == learner_id, r.status != "failed"))


def all_statement(learner_id: UUID):
    r = LetterRow
    return (select(r).where(r.learner_id == learner_id)
            .order_by(r.handed_in_at.desc(), r.id).limit(SHOWN))


def one_statement(learner_id: UUID, letter_id: UUID):
    r = LetterRow
    return select(r).where(r.id == letter_id, r.learner_id == learner_id)


def _unfinished(now: datetime):
    r = LetterRow
    return and_(r.status.in_(("waiting", "marking")), r.touched_at < now - LEFT_BEHIND)


def _left_behind(now: datetime):
    return and_(_unfinished(now), LetterRow.attempts < MAX_ATTEMPTS)


def given_up_statement(now: datetime):
    r = LetterRow
    return (update(r).where(_unfinished(now), r.attempts >= MAX_ATTEMPTS)
            .values(status="failed", touched_at=now)
            .execution_options(synchronize_session=False))


def claim_statement(letter_id: UUID, now: datetime):
    r = LetterRow
    return (update(r)
            .where(r.id == letter_id, r.attempts < MAX_ATTEMPTS,
                   or_(r.status == "waiting", _left_behind(now)))
            .values(status="marking", attempts=r.attempts + 1, touched_at=now)
            .returning(r))


def _held(letter: Letter):
    r = LetterRow
    return and_(r.id == letter.id, r.status == "marking", r.attempts == letter.attempts)


def again_statement(learner_id: UUID, letter_id: UUID, now: datetime):
    r = LetterRow
    return (update(r)
            .where(r.id == letter_id, r.learner_id == learner_id, r.status == "failed",
                   r.attempts < MAX_ATTEMPTS, r.body != "")
            .values(status="waiting", touched_at=now).returning(r.id))


def left_behind_statement(now: datetime, limit: int = 20):
    r = LetterRow
    return (select(r.id, LearnerRow).join(LearnerRow, LearnerRow.id == r.learner_id)
            .where(_left_behind(now)).order_by(r.touched_at).limit(limit))


def forget_letters_statement(before: datetime):
    """The words of letters handed in before `before` (app/sessions/forget.py). The
    result stays, with the sentences it is about, as a conversation's corrections do."""
    r = LetterRow
    return (update(r)
            .where(r.handed_in_at < before, r.body != "",
                   r.status.in_(("marked", "failed")))
            .values(body="").execution_options(synchronize_session=False))


def _letter(r: LetterRow) -> Letter:
    return Letter(r.id, r.learner_id, r.task, r.body, r.seconds, r.status, r.handed_in_at,
                  r.attempts, r.touched_at, r.marked_at, r.sheet, r.points or [],
                  r.marks or [])


def _results(marked: Marked) -> dict:
    return {"sheet": marked.sheet.model_dump(mode="json"),
            "points": [p.model_dump(mode="json") for p in marked.points],
            "marks": [m.model_dump(mode="json") for m in marked.marks]}


def fold(states: dict[str, PatternState], slips: dict[str, list[Example]], letter: Letter,
         rule: MasteryRule | None, now: datetime) -> list[PatternState]:
    """The letter's mistakes, folded as those of a conversation are; the changed ones. A
    correct use in writing says nothing about speaking, so there is none. The sentences are
    marked as a letter's: what they tell is made up for the task, so the tutor never hears
    them (`quoted` in app/brain/repository.py). The learner does, in the notebook."""
    talked = {key: s.last_session_id for key, s in states.items()}
    fold_patterns(states, slips, {}, session_id=letter.id, at=now,
                  spoken_at=letter.handed_in_at, rule=rule)
    changed = [s for s in states.values() if s.changed]
    for s in changed:
        s.last_session_id = talked.get(s.key)  # (that column is a conversation's)
        s.examples = [e | {"letter": True} if e.get("session_id") == str(letter.id) else e
                      for e in s.examples]
    return changed


class SqlLetters:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._reads = read_only(sessions)

    async def hand_in(self, learner_id: UUID, new: NewLetter, idem: Idem, most: int,
                      now: datetime) -> tuple[Letter, bool]:
        r = LetterRow
        async with self._sessions() as db, db.begin():
            await db.execute(learner_lock(learner_id))
            if (kept := await claim(db, idem)) is not None:
                row = await db.scalar(one_statement(learner_id, UUID(kept["letter"])))
                return _letter(row), False
            if await db.scalar(counted_statement(learner_id)) >= most:
                raise NoneLeft
            row = await db.scalar(insert(r).values(
                learner_id=learner_id, task=new.task, body=new.body, seconds=new.seconds,
                handed_in_at=now, touched_at=now).returning(r))
            letter = _letter(row)
            await remember(db, idem, {"letter": str(letter.id)})
        return letter, True

    async def all(self, learner_id: UUID) -> list[Letter]:
        async with self._reads() as db:
            return [_letter(r) for r in await db.scalars(all_statement(learner_id))]

    async def one(self, learner_id: UUID, letter_id: UUID) -> Letter | None:
        async with self._reads() as db:
            row = await db.scalar(one_statement(learner_id, letter_id))
            return _letter(row) if row else None

    async def again(self, learner_id: UUID, letter_id: UUID, now: datetime) -> bool:
        async with self._sessions() as db, db.begin():
            return await db.scalar(again_statement(learner_id, letter_id, now)) is not None

    async def claim(self, letter_id: UUID, now: datetime) -> Letter | None:
        async with self._sessions() as db, db.begin():
            row = await db.scalar(claim_statement(letter_id, now))
            return _letter(row) if row else None

    async def keep(self, letter: Letter, rule: MasteryRule | None, marked: Marked,
                   now: datetime) -> bool:
        m, r = LearnerMistakeRow, LetterRow
        async with self._sessions() as db, db.begin():
            await db.execute(learner_lock(letter.learner_id))
            done = await db.scalar(
                update(r).where(_held(letter))
                .values(status="marked", marked_at=now, touched_at=now, **_results(marked))
                .returning(r.id))
            if done is None:
                return False
            if marked.slips:
                rows = await db.scalars(select(m).where(
                    m.learner_id == letter.learner_id, m.pattern_key.in_(marked.slips)))
                states = {x.pattern_key: state_of(x) for x in rows}
                for s in fold(states, marked.slips, letter, rule, now):
                    await db.execute(pattern_upsert(letter.learner_id, s))
        return True

    async def give_back(self, letter: Letter, status: str, now: datetime) -> None:
        async with self._sessions() as db, db.begin():
            await db.execute(update(LetterRow).where(_held(letter))
                             .values(status=status, touched_at=now)
                             .execution_options(synchronize_session=False))

    async def left_behind(self, now: datetime) -> list[tuple[UUID, Learner]]:
        async with self._sessions() as db, db.begin():
            await db.execute(given_up_statement(now))
        async with self._reads() as db:
            return [(letter_id, Learner.model_validate(row)) for letter_id, row
                    in (await db.execute(left_behind_statement(now))).all()]


# ---- In memory (tests) ----------------------------------------------------------------

@dataclass
class InMemoryLetters:
    keys: InMemoryKeys = field(default_factory=InMemoryKeys)
    letters: dict[UUID, Letter] = field(default_factory=dict)
    memory: dict[UUID, dict[str, PatternState]] = field(default_factory=dict)

    def _mine(self, learner_id: UUID) -> Iterable[Letter]:
        return (x for x in self.letters.values() if x.learner_id == learner_id)

    async def hand_in(self, learner_id: UUID, new: NewLetter, idem: Idem, most: int,
                      now: datetime) -> tuple[Letter, bool]:
        if (kept := self.keys.claim(idem)) is not None:
            return self.letters[UUID(kept["letter"])], False
        if sum(x.status != "failed" for x in self._mine(learner_id)) >= most:
            self.keys.forget(idem)
            raise NoneLeft
        letter = Letter(uuid4(), learner_id, new.task, new.body, new.seconds, "waiting", now,
                        touched_at=now)
        self.letters[letter.id] = letter
        self.keys.remember(idem, {"letter": str(letter.id)})
        return letter, True

    async def all(self, learner_id: UUID) -> list[Letter]:
        return sorted(self._mine(learner_id), key=lambda x: x.handed_in_at, reverse=True)

    async def one(self, learner_id: UUID, letter_id: UUID) -> Letter | None:
        return next((x for x in self._mine(learner_id) if x.id == letter_id), None)

    async def again(self, learner_id: UUID, letter_id: UUID, now: datetime) -> bool:
        x = await self.one(learner_id, letter_id)
        if x is None or x.status != "failed" or x.attempts >= MAX_ATTEMPTS or not x.body:
            return False
        self.letters[x.id] = replace(x, status="waiting", touched_at=now)
        return True

    @staticmethod
    def _behind(x: Letter, now: datetime) -> bool:
        return x.status in ("waiting", "marking") and x.touched_at < now - LEFT_BEHIND

    async def claim(self, letter_id: UUID, now: datetime) -> Letter | None:
        x = self.letters.get(letter_id)
        if x is None or x.attempts >= MAX_ATTEMPTS or not (
                x.status == "waiting" or self._behind(x, now)):
            return None
        self.letters[x.id] = x = replace(x, status="marking", attempts=x.attempts + 1,
                                         touched_at=now)
        return x

    def _holds(self, letter: Letter) -> bool:
        x = self.letters[letter.id]
        return (x.status, x.attempts) == ("marking", letter.attempts)

    async def keep(self, letter: Letter, rule: MasteryRule | None, marked: Marked,
                   now: datetime) -> bool:
        if not self._holds(letter):
            return False
        self.letters[letter.id] = replace(letter, status="marked", marked_at=now,
                                          touched_at=now, **_results(marked))
        fold(self.memory.setdefault(letter.learner_id, {}), marked.slips, letter, rule, now)
        return True

    async def give_back(self, letter: Letter, status: str, now: datetime) -> None:
        if self._holds(letter):
            self.letters[letter.id] = replace(letter, status=status, touched_at=now)

    async def left_behind(self, now: datetime) -> list[tuple[UUID, Learner]]:
        behind = [x for x in self.letters.values() if self._behind(x, now)]
        for x in behind:
            if x.attempts >= MAX_ATTEMPTS:
                self.letters[x.id] = replace(x, status="failed", touched_at=now)
        return [(x.id, Learner(id=x.learner_id)) for x in behind if x.attempts < MAX_ATTEMPTS]


def get_letters() -> LetterRepository:
    return SqlLetters(get_sessionmaker())


def utc_now() -> datetime:
    return datetime.now(UTC)
