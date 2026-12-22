"""Saves one live session and its transcript while it runs.

The relay hands every upstream event to `observe()`, which only parses the
few events worth keeping. A background task writes finished turns every
few seconds, so a crash loses at most the turn being spoken. A database
problem is logged and the conversation carries on, unrecorded."""

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Protocol
from uuid import UUID, uuid4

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

EndReason = str  # "client" | "upstream" | "error" | "limit" | "idle" | "allowance"
END_REASONS = frozenset({"client", "upstream", "error", "limit", "idle", "allowance"})


@dataclass(frozen=True)
class CallMeta:
    """What a call is (the course, phase 3): the topic it is about, "free"
    or "mission", and how long it may run (None: no limit)."""

    topic_id: str | None = None
    mode: str = "free"
    limit_seconds: int | None = None


class Recorder(Protocol):
    @property
    def session_id(self) -> UUID | None:
        """The id of its `tutor_sessions` row, which may still be on its way;
        None: this conversation isn't recorded."""

    async def start(self) -> None: ...
    def observe(self, raw: str) -> None: ...
    async def finish(self, reason: EndReason, result: dict | None = None) -> None:
        """The call has ended; `result` is a mission's (app/live/mission.py)."""


class NullRecorder:
    session_id: UUID | None = None

    async def start(self) -> None:
        pass

    def observe(self, raw: str) -> None:
        pass

    async def finish(self, reason: EndReason, result: dict | None = None) -> None:
        pass


# How long the end of a call waits for a row that still isn't there.
_ROW_WITHIN = 5.0


class SessionRecorder:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        learner: Learner,
        start_event: dict,
        flush_every: float = 5.0,
        review: bool = False,
        call: CallMeta | None = None,
    ) -> None:
        s = start_event["session"]
        call = call or CallMeta()
        self._row = {
            "id": uuid4(),  # chosen here: known before the database has answered
            "learner_id": learner.id,
            "model": s["model"],
            "voice": s["audio"]["output"]["voice"],
            "level": str(learner.level),
            "instructions": s.get("instructions"),
            "topic_id": call.topic_id,
            "mode": call.mode,
            "limit_seconds": call.limit_seconds,
        }
        if review:  # the brain reviews it when it ends (app/brain/review.py)
            self._row["analysis_status"] = "pending"
        self._sessions = sessions
        self._every = flush_every
        self._log = SessionLog()
        self._pending: list[Turn] = []
        self._written: tuple[str | None, float | None] = (None, None)
        self._making: asyncio.Task | None = None
        self._lost = False  # the row could not be made
        self._task: asyncio.Task | None = None

    @property
    def _id(self) -> UUID:
        return self._row["id"]

    @property
    def session_id(self) -> UUID | None:
        """None: there is no record of this conversation."""
        return None if self._lost else self._id

    async def start(self) -> None:
        """Makes the conversation's row. Who doesn't wait that long goes on
        without it: it is still made, and what is said meanwhile is kept."""
        self._making = asyncio.create_task(self._make())
        await asyncio.shield(self._making)

    async def _make(self) -> None:
        try:
            async with self._sessions() as db, db.begin():
                await db.execute(insert(TutorSessionRow).values(**self._row))
        except Exception:
            log.exception("could not record the session; continuing without")
            self._lost = True
            return
        self._task = asyncio.create_task(self._flush_loop())

    def observe(self, raw: str) -> None:
        if self._making is not None and not self._lost:
            self._log.observe(raw)

    async def finish(self, reason: EndReason, result: dict | None = None) -> None:
        if self._making is None:
            return
        # (Not `wait_for`: that would wait for a hanging database to give up.)
        await asyncio.wait({self._making}, timeout=_ROW_WITHIN)
        if not self._making.done():
            log.warning("session %s: its row never came; nothing is recorded", self._id)
            self._making.cancel()
            self._lost = True
        if self._lost:
            return
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._pending += self._log.transcript.take_all()
        try:
            end: dict = {"ended_at": datetime.now(UTC),
                         "end_reason": reason if reason in END_REASONS else "error"}
            if result is not None:
                end["mission_result"] = result
            await self._flush(**end)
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


RecorderFactory = Callable[..., Recorder]  # (learner, start_event, call=CallMeta)


def get_recorder_factory(
    settings: Annotated[Settings, Depends(get_settings)],
) -> RecorderFactory:
    sessions = get_sessionmaker()
    review = settings.brain_enabled
    return lambda learner, start_event, call=None: SessionRecorder(
        sessions, learner, start_event, review=review, call=call
    )
