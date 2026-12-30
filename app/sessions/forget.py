"""Forgets what was said in conversations older than KEEP_TRANSCRIPTS_DAYS.

The wording goes: the text of every turn, the same words written down as a
dialogue (`clean_lines`), and the prompt the conversation started with, which
repeated what the tutor had noted before. What the review made of the
conversation stays until the account is deleted: its title, recap, summary and
notes for the next time, the corrections with the sentence each is
about, and the words. So does how long it was. The tutor's voice reading
those sentences (app/say_again/) goes with the wording. An exam letter
(app/letters/) is forgotten the same way: its text goes, its result stays.

The turns themselves stay, empty: a session is a conversation, and counts as
one in the notebook, because the learner said something in it.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import and_, case, func, not_, null, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.brain.repository import MAX_ATTEMPTS, STUCK_AFTER
from app.core.db import get_sessionmaker
from app.letters.repository import forget_letters_statement
from app.say_again.repository import forget_clips_statement
from app.sessions.models import SessionTurnRow, TutorSessionRow
from app.tutor.registry import TUTORS

log = logging.getLogger(__name__)

# The first pass waits: a review the last stop left over reads the words, and
# starts first (app/brain/review.py). Then every few hours.
FIRST_AFTER = 60.0
EVERY = 6 * 3600.0
# A review still owed holds a conversation back, but no longer than this.
OWED_FOR = timedelta(days=7)
# Conversations in one transaction, and transactions in one pass; what is
# left waits for the next pass.
BATCH, BATCHES = 100, 50


class Transcripts(Protocol):
    async def forget(self, now: datetime, keep: timedelta) -> int:
        """Forgets the wording of conversations that ended longer than `keep`
        ago; how many there were."""


def _owed():
    """A review that will still be tried (app.brain.repository.stale)."""
    s = TutorSessionRow
    return and_(func.coalesce(s.analysis_status, "").in_(("pending", "failed", "running")),
                s.analysis_attempts < MAX_ATTEMPTS)


def due_statement(now: datetime, keep: timedelta, limit: int):
    """Conversations that are old enough and have words left. One that never
    ended (its server died) is as old as its start."""
    s, t = TutorSessionRow, SessionTurnRow
    ended = func.coalesce(s.ended_at, s.started_at)
    at_work = and_(func.coalesce(s.analysis_status, "") == "running",
                   func.coalesce(s.analysis_at, s.started_at) >= now - STUCK_AFTER)
    said = select(t.id).where(t.session_id == s.id, t.text != "").exists()
    prompt = and_(s.instructions.is_not(None),
                  s.instructions.not_in([tutor.opening for tutor in TUTORS.values()]))
    return (select(s.id)
            .where(ended < now - keep, not_(at_work),
                   or_(not_(_owed()), ended < now - keep - OWED_FOR),
                   or_(said, prompt))
            .order_by(s.started_at)
            .limit(limit))


def session_statement(ids: list):
    """Of the prompt only its start stays: it says whose the conversation was
    (`session_tutor`). A review that never came has nothing to read now."""
    s = TutorSessionRow
    return (update(s).where(s.id.in_(ids))
            .values(instructions=case(*((s.instructions.startswith(t.opening), t.opening)
                                        for t in TUTORS.values()), else_=null()),
                    clean_lines=null(),
                    analysis_status=case((_owed(), "skipped"), else_=s.analysis_status))
            .execution_options(synchronize_session=False))


def turns_statement(ids: list):
    t = SessionTurnRow
    return (update(t).where(t.session_id.in_(ids), t.text != "").values(text="")
            .execution_options(synchronize_session=False))


class SqlTranscripts:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def forget(self, now: datetime, keep: timedelta) -> int:
        forgotten = 0
        for _ in range(BATCHES):
            async with self._sessions() as db, db.begin():
                ids = list((await db.scalars(due_statement(now, keep, BATCH))).all())
                if ids:
                    await db.execute(turns_statement(ids))
                    await db.execute(session_statement(ids))
                    await db.execute(forget_clips_statement(ids))
            forgotten += len(ids)
            if len(ids) < BATCH:
                break
        async with self._sessions() as db, db.begin():  # (letters are no conversations)
            await db.execute(forget_letters_statement(now - keep))
        return forgotten


def get_transcripts() -> Transcripts:
    return SqlTranscripts(get_sessionmaker())


async def forget_forever(transcripts: Transcripts, keep: timedelta, *,
                         first: float | None = None, every: float = EVERY) -> None:
    await asyncio.sleep(FIRST_AFTER if first is None else first)
    while True:
        try:
            if n := await transcripts.forget(datetime.now(UTC), keep):
                log.info("forgot the wording of %d conversations older than %d days",
                         n, keep.days)
        except Exception:
            log.warning("forgetting old conversations failed", exc_info=True)
        await asyncio.sleep(every)
