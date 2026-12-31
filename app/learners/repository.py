"""Reading and writing learner profiles. Each call is one short session,
safe to use from a long-lived WebSocket: reads without a transaction
(app/core/db.py `read_only`), writes in one."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.brain.repository import learner_lock
from app.chat.repository import end_statement
from app.core.db import get_sessionmaker, read_only
from app.core.idempotency import Idem, InMemoryKeys, claim, remember
from app.core.security import AuthUser
from app.learners.models import LearnerRow
from app.learners.missed_calls import still_offers
from app.learners.schemas import CALL_EARLY, History, Learner, LearnerPatch, first_name
from app.level_offer.noted import note_level
from app.sessions.models import TutorSessionRow, session_tutor
from app.tutor.registry import TutorId

# Columns a patch may change, written back from the patched Learner.
_WRITABLE = (
    "display_name", "native_language", "other_languages", "timezone",
    "level", "level_source", "target_level", "target_date", "goals", "exam",
    "goal_note", "topics", "daily_goal_minutes", "onboarded_at",
)


@dataclass(frozen=True)
class AgreedCall:
    """The next call as the two agreed on it: when, and what the tutor opens
    with, once that is written."""

    at: datetime
    question: str | None = None


class LearnerRepository(Protocol):
    async def get_or_create(self, user: AuthUser) -> Learner: ...
    async def update(self, learner_id: UUID, patch: LearnerPatch, *,
                     idem: Idem | None = None,
                     edited_at: datetime | None = None) -> Learner:
        """The patch applied, the latest edit winning (`edited_at`: when the
        learner made it). With `idem`, done once: the same key answers with
        the stored result (app/core/idempotency.py)."""
    async def history(self, learner_id: UUID) -> History: ...
    async def just_agreed(self, learner_id: UUID, now: datetime) -> AgreedCall | None:
        """The next call they agreed on in their last conversation, if it is
        still to come."""
    async def delete(self, learner_id: UUID) -> None:
        """The account and all that is theirs; nothing if it is gone already."""


class SqlLearnerRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession],
                 reads: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._sessions = sessions
        self._reads = reads or read_only(sessions)

    async def get_or_create(self, user: AuthUser) -> Learner:
        """Their profile; created on first sign-in, named after their Google
        account. Raises PermissionError if the auth user no longer exists.

        Every request starts here, so the common case is one read without a
        transaction; only a first sign-in opens one to insert."""
        async with self._reads() as db:
            row = await db.get(LearnerRow, user.id)
            if row is not None:
                return Learner.model_validate(row)
        async with self._sessions() as db, db.begin():
            row = await db.get(LearnerRow, user.id)
            if row is None:
                try:
                    await db.execute(
                        insert(LearnerRow)
                        .values(id=user.id, display_name=first_name(user.full_name))
                        .on_conflict_do_nothing(index_elements=[LearnerRow.id])
                    )
                except IntegrityError as e:  # deleted from auth.users
                    raise PermissionError("unknown user") from e
                row = await db.get(LearnerRow, user.id)
            return Learner.model_validate(row)

    async def update(self, learner_id: UUID, patch: LearnerPatch, *,
                     idem: Idem | None = None,
                     edited_at: datetime | None = None) -> Learner:
        async with self._sessions() as db, db.begin():
            # (First, as in app/facts/forget.py: two phones at the same moment.)
            await db.execute(learner_lock(learner_id))
            if (stored := await claim(db, idem)) is not None:
                return Learner.model_validate(stored)
            row = await db.get(LearnerRow, learner_id, with_for_update=True)
            if row is None:
                raise LookupError(learner_id)
            before = Learner.model_validate(row)
            new = patch.apply(before, datetime.now(UTC), edited_at)
            if new.level != before.level:
                # The tutor would go on writing at the level before: a conversation in
                # writing has the prompt it began with. The next message begins a new one.
                await db.execute(end_statement(learner_id))
            for name in _WRITABLE:
                setattr(row, name, getattr(new, name))
            row.preferences = new.preferences.model_dump(mode="json", exclude_none=True)
            row.edited_at = {k: v.isoformat() for k, v in new.edited_at.items()}
            await db.flush()
            await db.refresh(row)  # picks up updated_at from the trigger
            updated = Learner.model_validate(row)
            await remember(db, idem, updated.model_dump(mode="json"))
        note_level(before, updated)
        return updated

    async def history(self, learner_id: UUID) -> History:
        async with self._reads() as db:
            counts = (await db.execute(sessions_by_tutor_statement(learner_id))).all()
            last = (await db.execute(last_session_statement(learner_id))).first()
            notes = (await db.execute(last_notes_statement(learner_id))).first()
            call = (await db.execute(agreed_call_statement(learner_id))).first()
            offers = await still_offers(db, learner_id, datetime.now(UTC))
        if call and last and last.called_at and happened(
                call.next_call_at, call.started_at, last.called_at):
            call = None
        by_tutor = {TutorId(r.tutor): r.sessions for r in counts}
        return History(
            sessions=sum(by_tutor.values()),
            last_started_at=last.started_at if last else None,
            last_notes=notes.notes_for_next_time if notes else None,
            last_tutor=TutorId(last.tutor) if last else None,
            notes_tutor=TutorId(notes.tutor) if notes else None,
            by_tutor=by_tutor,
            call_at=call.next_call_at if call else None,
            call_question=call.next_question if call else None,
            offer_call=offers,
        )

    async def just_agreed(self, learner_id: UUID, now: datetime) -> AgreedCall | None:
        async with self._reads() as db:
            row = (await db.execute(just_agreed_statement(learner_id))).first()
        if row is None or row.next_call_at is None or row.next_call_at <= now:
            return None
        return AgreedCall(row.next_call_at, row.next_question)

    async def delete(self, learner_id: UUID) -> None:
        # Supabase's own row: the sign-in and every table of ours hang on it
        # with "on delete cascade" (tests/test_me.py watches over that).
        async with self._sessions() as db, db.begin():
            await db.execute(_DELETE_ACCOUNT, {"id": learner_id})


_DELETE_ACCOUNT = text("delete from auth.users where id = :id")


def sessions_by_tutor_statement(learner_id: UUID):
    """How many conversations the learner has had with each tutor."""
    theirs = (select(session_tutor())
              .where(TutorSessionRow.learner_id == learner_id)
              .subquery())
    return (select(theirs.c.tutor, func.count().label("sessions"))
            .group_by(theirs.c.tutor))


def last_session_statement(learner_id: UUID):
    """Their last conversation, and when the last one in speaking was
    (`called_at`): one in writing (app/chat/) is never the call they agreed on."""
    s = TutorSessionRow
    called = (select(func.max(s.started_at))
              .where(s.learner_id == learner_id, s.mode != "text")
              .scalar_subquery().label("called_at"))
    return (select(s.started_at, session_tutor(), called)
            .where(s.learner_id == learner_id)
            .order_by(s.started_at.desc())
            .limit(1))


def agreed_call_statement(learner_id: UUID):
    s = TutorSessionRow
    return (select(s.next_call_at, s.next_question, s.started_at)
            .where(s.learner_id == learner_id, s.next_call_at.is_not(None))
            .order_by(s.started_at.desc())
            .limit(1))


def just_agreed_statement(learner_id: UUID):
    s = TutorSessionRow
    return (select(s.next_call_at, s.next_question)
            .where(s.learner_id == learner_id, s.mode != "text")
            .order_by(s.started_at.desc())
            .limit(1))


def happened(call_at: datetime, agreed_in: datetime, last: datetime) -> bool:
    """Whether the learner's `last` conversation was the call agreed for
    `call_at` in the one that started at `agreed_in`."""
    return last > agreed_in and last >= call_at - CALL_EARLY


def last_notes_statement(learner_id: UUID):
    s = TutorSessionRow
    return (select(s.notes_for_next_time, session_tutor())
            .where(s.learner_id == learner_id, s.notes_for_next_time.is_not(None))
            .order_by(s.started_at.desc())
            .limit(1))


class InMemoryLearners:
    """The same in memory, for tests: profiles by id, keyed writes through
    the shared `InMemoryKeys`."""

    def __init__(self, keys: InMemoryKeys | None = None) -> None:
        self.rows: dict[UUID, Learner] = {}
        self.histories: dict[UUID, History] = {}
        self.agreed: dict[UUID, AgreedCall] = {}  # in their last conversation
        self.deleted: set[UUID] = set()
        self.keys = keys or InMemoryKeys()

    async def get_or_create(self, user: AuthUser) -> Learner:
        if user.id in self.deleted:
            raise PermissionError("unknown user")
        if user.id not in self.rows:
            self.rows[user.id] = Learner(id=user.id, display_name=first_name(user.full_name))
        return self.rows[user.id]

    async def update(self, learner_id: UUID, patch: LearnerPatch, *,
                     idem: Idem | None = None,
                     edited_at: datetime | None = None) -> Learner:
        if (stored := self.keys.claim(idem)) is not None:
            return Learner.model_validate(stored)
        before = self.rows[learner_id]
        try:
            new = patch.apply(before, datetime.now(UTC), edited_at)
        except Exception:
            self.keys.forget(idem)
            raise
        self.rows[learner_id] = new
        self.keys.remember(idem, new.model_dump(mode="json"))
        note_level(before, new)
        return new

    async def history(self, learner_id: UUID) -> History:
        return self.histories.get(learner_id, History())

    async def just_agreed(self, learner_id: UUID, now: datetime) -> AgreedCall | None:
        call = self.agreed.get(learner_id)
        return call if call is not None and call.at > now else None

    async def delete(self, learner_id: UUID) -> None:
        self.deleted.add(learner_id)
        self.rows.pop(learner_id, None)
        self.histories.pop(learner_id, None)


def get_learner_repo() -> LearnerRepository:
    return SqlLearnerRepository(get_sessionmaker())
