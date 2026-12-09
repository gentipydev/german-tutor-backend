"""Saves one live session and its transcript while it runs.

The relay hands every upstream event to `observe()`, which only parses the
few events worth keeping. A background task writes finished turns every
few seconds, so a crash loses at most the turn being spoken. A database
problem is logged and the conversation carries on, unrecorded."""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends

from sqlalchemy import insert, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker
from app.learners.schemas import Learner
from app.sessions.models import SessionTurnRow, TutorSessionRow
from app.sessions.transcript import SessionLog, Turn

log = logging.getLogger(__name__)

EndReason = str  # "client" | "upstream" | "error"


class Recorder(Protocol):
    @property
    def session_id(self) -> UUID | None:
        """The `tutor_sessions` row, once `start()` has made it."""

    async def start(self) -> None: ...
    def observe(self, raw: str) -> None: ...
    async def finish(self, reason: EndReason) -> None: ...


class NullRecorder:
    session_id: UUID | None = None

    async def start(self) -> None:
        pass

    def observe(self, raw: str) -> None:
        pass

    async def finish(self, reason: EndReason) -> None:
        pass


class SessionRecorder:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        learner: Learner,
        start_event: dict,
        flush_every: float = 5.0,
        review: bool = False,
    ) -> None:
        s = start_event["session"]
        self._row = {
            "learner_id": learner.id,
            "model": s["model"],
            "voice": s["audio"]["output"]["voice"],
            "level": str(learner.level),
            "instructions": s.get("instructions"),
        }
        if review:  # the brain reviews it when it ends (app/brain/review.py)
            self._row["analysis_status"] = "pending"
        self._sessions = sessions
        self._every = flush_every
        self._log = SessionLog()
        self._pending: list[Turn] = []
        self._written: tuple[str | None, float | None] = (None, None)
        self._id: UUID | None = None
        self._task: asyncio.Task | None = None

    @property
    def session_id(self) -> UUID | None:
        return self._id

    async def start(self) -> None:
        try:
            async with self._sessions() as db, db.begin():
                self._id = await db.scalar(
                    insert(TutorSessionRow).values(**self._row).returning(TutorSessionRow.id)
                )
        except Exception:
            log.exception("could not record the session; continuing without")
            return
        self._task = asyncio.create_task(self._flush_loop())

    def observe(self, raw: str) -> None:
        if self._id is not None:
            self._log.observe(raw)

    async def finish(self, reason: EndReason) -> None:
        if self._id is None:
            return
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._pending += self._log.transcript.take_all()
        try:
            await self._flush(
                ended_at=datetime.now(UTC),
                end_reason=reason if reason in ("client", "upstream", "error") else "error",
            )
        except Exception:
            log.exception("could not save the end of session %s", self._id)

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self._every)
            try:
                await self._flush()
            except Exception:
                log.warning("session %s: flush failed, will retry", self._id, exc_info=True)

    async def _flush(self, **end: object) -> None:
        self._pending += self._log.transcript.take_completed()
        batch = list(self._pending)
        meta = (self._log.upstream_session_id, self._log.billed_seconds)
        values = dict(end)
        if meta != self._written:
            seconds = Decimal(str(meta[1])) if meta[1] is not None else None
            values |= {"upstream_session_id": meta[0], "billed_seconds": seconds}
        if not batch and not values:
            return
        async with self._sessions() as db, db.begin():
            if batch:
                # Idempotent: a write cut short by cancellation may have landed.
                await db.execute(
                    pg_insert(SessionTurnRow)
                    .values([
                        {
                            "session_id": self._id,
                            "seq": t.seq,
                            "speaker": t.speaker,
                            "text": t.text,
                            "start_ms": t.start_ms,
                            "end_ms": t.end_ms,
                        }
                        for t in batch
                    ])
                    .on_conflict_do_nothing(index_elements=["session_id", "seq"])
                )
            if values:
                await db.execute(
                    update(TutorSessionRow)
                    .where(TutorSessionRow.id == self._id)
                    .values(**values)
                )
        del self._pending[: len(batch)]
        self._written = meta


RecorderFactory = Callable[[Learner, dict], Recorder]


def get_recorder_factory(
    settings: Annotated[Settings, Depends(get_settings)],
) -> RecorderFactory:
    sessions = get_sessionmaker()
    review = settings.brain_enabled
    return lambda learner, start_event: SessionRecorder(
        sessions, learner, start_event, review=review
    )
