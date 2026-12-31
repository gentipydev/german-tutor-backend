"""Saves one live session and its transcript while it runs.

Its row is written as the call starts (`CallLog.open`, with `session_row`).
The relay hands every upstream event to `observe()`, which only parses the
few events worth keeping. A background task writes finished turns every
few seconds, so a crash loses at most the turn being spoken. A database
problem is logged and the conversation carries on, unrecorded.

The same task sees when a newer call of the learner's has ended this one in
the database (from another server process), and says so."""

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Protocol
from uuid import UUID, uuid4

from fastapi import Depends

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker, read_only
from app.learners.schemas import Learner
from app.sessions.models import SessionTurnRow, TutorSessionRow
from app.sessions.transcript import SessionLog, Turn
from app.watch.reports import report

log = logging.getLogger(__name__)

EndReason = str  # "client" | "upstream" | "error" | "limit" | "idle" | "allowance"
END_REASONS = frozenset({"client", "upstream", "error", "limit", "idle", "allowance"})


@dataclass(frozen=True)
class CallMeta:
    """What a call is (the course, phase 3): the topic it is about, "free"
    or "mission", how long it may run (None: no limit), its row (None: it
    isn't recorded), and the `open_call` that row is still waiting for, if the
    call didn't."""

    topic_id: str | None = None
    mode: str = "free"
    limit_seconds: int | None = None
    session_id: UUID | None = None
    opening: asyncio.Task | None = None


def session_row(learner: Learner, start_event: dict, *, topic_id: str | None,
                mode: str, review: bool, not_kept: Iterable[str] = (),
                begun: dict | None = None) -> dict:
    """What `tutor_sessions` keeps of a call as it starts; whose it is and its
    limit are added there (`CallLog.open`). With `review` the brain reviews
    it when it ends (app/brain/review.py). `not_kept`: what the prompt goes without
    (`CallSpec.not_kept`). `begun`: what its result says already now (`Play.begun`)."""
    s = start_event["session"]
    prompt = s.get("instructions")
    for text in not_kept:
        prompt = prompt.replace(text, "")
    row = {
        "id": uuid4(),  # chosen here: known before the database has answered
        "model": s["model"],
        "voice": s["audio"]["output"]["voice"],
        "level": str(learner.level),
        "instructions": prompt,
        "topic_id": topic_id,
        "mode": mode,
    }
    if begun is not None:  # (the result takes its place at the end, without the mark)
        row["mission_result"] = begun | {"begun": True}
    return row | {"analysis_status": "pending"} if review else row


class Recorder(Protocol):
    @property
    def session_id(self) -> UUID | None:
        """The call's `tutor_sessions` row, which may still be on its way; None:
        it isn't recorded."""

    async def start(self, on_replaced: Callable[[], None]) -> None:
        """The call runs. `on_replaced`: a newer one has taken its place."""

    def observe(self, raw: str) -> None: ...
    async def finish(self, reason: EndReason, result: dict | None = None) -> None:
        """The call has ended; `result` is a mission's (app/live/mission.py)."""


class NullRecorder:
    session_id: UUID | None = None

    async def start(self, on_replaced: Callable[[], None]) -> None:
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
        session_id: UUID | None,
        flush_every: float = 5.0,
        opening: asyncio.Task | None = None,
    ) -> None:
        self._sessions = sessions
        self._reads = read_only(sessions)
        self._every = flush_every
        self._log = SessionLog()
        self._pending: list[Turn] = []
        self._written: tuple[str | None, float | None] = (None, None)
        self._id = session_id
        self._opening = opening
        self._task: asyncio.Task | None = None

    @property
    def session_id(self) -> UUID | None:
        return self._id

    async def start(self, on_replaced: Callable[[], None]) -> None:
        if self._id is not None:
            self._task = asyncio.create_task(self._flush_loop(on_replaced))

    def observe(self, raw: str) -> None:
        if self._id is not None:
            self._log.observe(raw)

    async def finish(self, reason: EndReason, result: dict | None = None) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if not await self._has_row(_ROW_WITHIN):
            return
        self._pending += self._log.transcript.take_all()
        try:
            end: dict = {"ended_at": datetime.now(UTC),
                         "end_reason": reason if reason in END_REASONS else "error"}
            if result is not None:
                end["mission_result"] = result
            await self._flush(**end)
        except Exception as e:
            log.exception("could not save the end of session %s", self._id)
            report("saved", what="the end", ok=False, error=repr(e))

    async def _has_row(self, within: float | None = None) -> bool:
        """Waits for a row that is still on its way. What is said meanwhile is
        kept; without a row there is no record of this conversation."""
        if self._opening is not None:
            # (Not `wait_for`: that would wait for a hanging database to give up.)
            await asyncio.wait({self._opening}, timeout=within)
            why = "the database did not take its entry"
            try:
                self._id = self._opening.result().session_id
            except (Exception, asyncio.CancelledError) as e:  # it failed, or takes too long
                log.warning("session %s: its row never came; nothing is recorded",
                            self._id, exc_info=True)
                why = repr(e)
                self._opening.cancel()
                self._id = None
            self._opening = None
            if self._id is None:
                report("saved", what="this call", ok=False, error=why)
        return self._id is not None

    async def _flush_loop(self, on_replaced: Callable[[], None]) -> None:
        if not await self._has_row():
            return
        replaced = False
        while True:
            await asyncio.sleep(self._every)
            try:
                await self._flush()
                if not replaced and await self._has_ended():
                    replaced = True
                    on_replaced()
            except Exception as e:
                log.warning("session %s: flush failed, will retry", self._id, exc_info=True)
                report("saved", what="turns", ok=False, error=repr(e))

    async def _has_ended(self) -> bool:
        """Whether its row has an end while it runs: only a newer call of the
        learner's writes one (`CallLog.open`)."""
        async with self._reads() as db:
            return await db.scalar(select(TutorSessionRow.ended_at)
                                   .where(TutorSessionRow.id == self._id)) is not None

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
        report("saved", what="turns", ok=True, count=len(batch))


RecorderFactory = Callable[..., Recorder]  # (learner, start_event, call=CallMeta)


def get_recorder_factory(
    settings: Annotated[Settings, Depends(get_settings)],
) -> RecorderFactory:
    sessions = get_sessionmaker()
    return lambda learner, start_event, call=CallMeta(): SessionRecorder(
        sessions, call.session_id, opening=call.opening)
