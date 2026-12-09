"""Reading and writing learner profiles. Each call is one short transaction
on its own session, safe to use from a long-lived WebSocket."""

from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import get_sessionmaker
from app.core.security import AuthUser
from app.learners.models import LearnerRow
from app.learners.schemas import History, Learner, LearnerPatch, first_name
from app.sessions.models import TutorSessionRow

# Columns a patch may change, written back from the patched Learner.
_WRITABLE = (
    "display_name", "native_language", "other_languages", "timezone",
    "level", "level_source", "target_level", "target_date", "goals", "exam",
    "goal_note", "topics", "daily_goal_minutes", "onboarded_at",
)


class LearnerRepository(Protocol):
    async def get_or_create(self, user: AuthUser) -> Learner: ...
    async def update(self, learner_id: UUID, patch: LearnerPatch) -> Learner: ...
    async def history(self, learner_id: UUID) -> History: ...


class SqlLearnerRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_or_create(self, user: AuthUser) -> Learner:
        """Their profile; created on first sign-in, named after their Google
        account. Raises PermissionError if the auth user no longer exists."""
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

    async def update(self, learner_id: UUID, patch: LearnerPatch) -> Learner:
        async with self._sessions() as db, db.begin():
            row = await db.get(LearnerRow, learner_id, with_for_update=True)
            if row is None:
                raise LookupError(learner_id)
            new = patch.apply(Learner.model_validate(row), datetime.now(UTC))
            for name in _WRITABLE:
                setattr(row, name, getattr(new, name))
            row.preferences = new.preferences.model_dump(mode="json", exclude_none=True)
            await db.flush()
            await db.refresh(row)  # picks up updated_at from the trigger
            return Learner.model_validate(row)

    async def history(self, learner_id: UUID) -> History:
        async with self._sessions() as db:
            count = await db.scalar(
                select(func.count()).where(TutorSessionRow.learner_id == learner_id)
            )
            last_started = await db.scalar(
                select(TutorSessionRow.started_at)
                .where(TutorSessionRow.learner_id == learner_id)
                .order_by(TutorSessionRow.started_at.desc())
                .limit(1)
            )
            notes = await db.scalar(
                select(TutorSessionRow.notes_for_next_time)
                .where(
                    TutorSessionRow.learner_id == learner_id,
                    TutorSessionRow.notes_for_next_time.is_not(None),
                )
                .order_by(TutorSessionRow.started_at.desc())
                .limit(1)
            )
        return History(sessions=count or 0, last_started_at=last_started, last_notes=notes)


def get_learner_repo() -> LearnerRepository:
    return SqlLearnerRepository(get_sessionmaker())
