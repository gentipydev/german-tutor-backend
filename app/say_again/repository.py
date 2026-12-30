"""The sentences of a conversation, in the database and (for tests) in memory.
Every statement names the learner: nobody reaches another's."""

from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import get_sessionmaker
from app.say_again.models import Sentence, SentenceRow
from app.sessions.models import TutorSessionRow
from app.tutor.registry import NICO, Tutor, tutor_of_prompt

# A reading that is still not there after this long was lost with its server.
LOST_AFTER = timedelta(seconds=90)
MAX_TRIES = 2


@dataclass(frozen=True)
class Kept:
    ord: int
    pattern_key: str
    said: str
    sentence: str
    voice: str | None = None  # coming, ready, none; None: nobody asked
    clip: bytes | None = None
    clip_samples: int | None = None
    practised_at: datetime | None = None
    voice_at: datetime | None = None
    voice_tries: int = 0


@dataclass(frozen=True)
class Reading:
    """What there is to read, and in whose voice."""

    tutor: Tutor
    voice: str
    sentences: list[Kept]


class SentenceRepository(Protocol):
    async def of(self, learner_id: UUID, session_id: UUID) -> list[Kept]: ...

    async def claim(self, learner_id: UUID, session_id: UUID) -> Reading | None:
        """Takes the sentences nobody has read yet, for one reading; None:
        there are none. Two that ask at once don't both get them."""

    async def read(self, session_id: UUID, ord: int, clip: bytes | None,
                   samples: int | None = None) -> None:
        """A sentence's clip; None: it didn't work."""

    async def practised(self, learner_id: UUID, session_id: UUID, ord: int) -> bool:
        """The learner said it again; whether there is such a sentence."""


def add_statement(session_id: UUID, learner_id: UUID, sentences: list[Sentence]):
    """For the review, in its own transaction (app/brain/repository.py)."""
    return (pg_insert(SentenceRow)
            .values([{"session_id": session_id, "learner_id": learner_id, "ord": i,
                      "pattern_key": s.pattern_key, "said": s.said, "sentence": s.sentence}
                     for i, s in enumerate(sentences)])
            .on_conflict_do_nothing(index_elements=["session_id", "ord"]))


def brought_back_statement(learner_id: UUID, unquoted: Collection[UUID] = ()):
    """A sentence said again since their last conversation began: the next one
    may bring it back, and only the next one. None of the conversations that he is never
    quoted from (app/brain/repository.py, `totals_statement`)."""
    r, s = SentenceRow, TutorSessionRow
    last = select(func.max(s.started_at)).where(s.learner_id == learner_id).scalar_subquery()
    return (select(r.sentence)
            .where(r.learner_id == learner_id, r.practised_at >= last,
                   r.session_id.not_in(unquoted))
            .order_by(r.practised_at.desc(), r.ord)
            .limit(1))


def forget_clips_statement(session_ids: list[UUID]):
    """The sound goes with the conversation's wording (app/sessions/forget.py)."""
    r = SentenceRow
    return (update(r).where(r.session_id.in_(session_ids), r.clip.is_not(None))
            .values(clip=None, clip_samples=None, voice="none")
            .execution_options(synchronize_session=False))


def _free(now: datetime):
    r = SentenceRow
    return and_(r.voice_tries < MAX_TRIES,
                or_(r.voice.is_(None),
                    and_(r.voice == "coming", r.voice_at < now - LOST_AFTER)))


def claim_statement(learner_id: UUID, session_id: UUID, now: datetime):
    r = SentenceRow
    return (update(r)
            .where(r.session_id == session_id, r.learner_id == learner_id, _free(now))
            .values(voice="coming", voice_at=now, voice_tries=r.voice_tries + 1)
            .returning(r.ord, r.pattern_key, r.said, r.sentence))


class SqlSentences:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def of(self, learner_id: UUID, session_id: UUID) -> list[Kept]:
        r = SentenceRow
        async with self._sessions() as db:
            rows = (await db.scalars(
                select(r).where(r.session_id == session_id, r.learner_id == learner_id)
                .order_by(r.ord))).all()
        return [Kept(x.ord, x.pattern_key, x.said, x.sentence, x.voice, x.clip,
                     x.clip_samples, x.practised_at, x.voice_at, x.voice_tries) for x in rows]

    async def claim(self, learner_id: UUID, session_id: UUID) -> Reading | None:
        s = TutorSessionRow
        async with self._sessions() as db, db.begin():
            rows = (await db.execute(
                claim_statement(learner_id, session_id, datetime.now(UTC)))).all()
            if not rows:
                return None
            session = (await db.execute(
                select(s.voice, s.instructions)
                .where(s.id == session_id, s.learner_id == learner_id))).one()
        return Reading(tutor_of_prompt(session.instructions), session.voice,
                       [Kept(*row, voice="coming") for row in sorted(rows)])

    async def read(self, session_id: UUID, ord: int, clip: bytes | None,
                   samples: int | None = None) -> None:
        r = SentenceRow
        async with self._sessions() as db, db.begin():
            await db.execute(
                update(r).where(r.session_id == session_id, r.ord == ord)
                .values(voice="ready" if clip else "none", clip=clip or None,
                        clip_samples=samples if clip else None))

    async def practised(self, learner_id: UUID, session_id: UUID, ord: int) -> bool:
        r = SentenceRow
        async with self._sessions() as db, db.begin():
            found = await db.scalar(
                update(r).where(r.session_id == session_id, r.learner_id == learner_id,
                                r.ord == ord)
                .values(practised_at=func.coalesce(r.practised_at, func.now()))
                .returning(r.ord))
        return found is not None


class InMemorySentences:
    """The same, for tests."""

    def __init__(self) -> None:
        self.rows: dict[UUID, tuple[UUID, dict[int, Kept]]] = {}
        self.tutor, self.voice = NICO, "cedar"

    def add(self, learner_id: UUID, session_id: UUID, sentences: list[Sentence]) -> None:
        self.rows[session_id] = (learner_id, {
            i: Kept(i, s.pattern_key, s.said, s.sentence) for i, s in enumerate(sentences)})

    def _mine(self, learner_id: UUID, session_id: UUID) -> dict[int, Kept]:
        owner, rows = self.rows.get(session_id, (None, {}))
        return rows if owner == learner_id else {}

    async def of(self, learner_id: UUID, session_id: UUID) -> list[Kept]:
        return list(self._mine(learner_id, session_id).values())

    async def claim(self, learner_id: UUID, session_id: UUID) -> Reading | None:
        rows, now = self._mine(learner_id, session_id), datetime.now(UTC)
        free = [k for k in rows.values() if k.voice_tries < MAX_TRIES and (
            k.voice is None or (k.voice == "coming" and k.voice_at < now - LOST_AFTER))]
        for k in free:
            rows[k.ord] = replace(k, voice="coming", voice_at=now, voice_tries=k.voice_tries + 1)
        return Reading(self.tutor, self.voice, [rows[k.ord] for k in free]) if free else None

    async def read(self, session_id: UUID, ord: int, clip: bytes | None,
                   samples: int | None = None) -> None:
        rows = self.rows[session_id][1]
        rows[ord] = replace(rows[ord], voice="ready" if clip else "none", clip=clip,
                            clip_samples=samples)

    async def practised(self, learner_id: UUID, session_id: UUID, ord: int) -> bool:
        rows = self._mine(learner_id, session_id)
        if ord not in rows:
            return False
        rows[ord] = replace(rows[ord],
                            practised_at=rows[ord].practised_at or datetime.now(UTC))
        return True


def get_sentences() -> SentenceRepository:
    return SqlSentences(get_sessionmaker())
