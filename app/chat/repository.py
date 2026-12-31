"""Written conversations in the database and (for tests) in memory.

- **A message and its answer are stored together**, once the answer is complete, in
  one transaction with the message's idempotency key: sent again, it is answered from
  there and counts once. So a conversation never has a message without an answer.
- One conversation is open per learner (the index `tutor_sessions_writing`). It ends
  when nobody has written for CHAT_QUIET_HOURS (`close_quiet`), with a new level of the
  learner's (app/learners/repository.py), or when the next message begins a new one: with
  the other tutor, or after such a silence. `ended_at` is then the time of its last line,
  and the review takes it (app/brain/review.py, `sweep`).
- Every statement names the learner: nobody reads or reports another's."""

import asyncio
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import and_, func, insert, literal, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.brain.models import SessionFindingRow
from app.brain.repository import learner_lock
from app.chat.models import AnswerReportRow, Kept, Line, Reason, Shown, Speaker, Talk
from app.core.db import get_sessionmaker, read_only
from app.core.idempotency import Idem, InMemoryKeys, KeyReused, claim, remember, stored_statement
from app.learners.schemas import Learner
from app.notebook.repository import FindingRow
from app.sessions.models import SessionTurnRow, TutorSessionRow
from app.tutor.registry import Tutor

log = logging.getLogger(__name__)

SHOWN = 60  # the newest lines on the page; what is older is in the notebook
FIRST_AFTER, EVERY = 30.0, 300.0


@dataclass(frozen=True)
class NewLines:
    """What one message adds to `talk`: the tutor's first line, if the page began with
    one, the message and its answer."""

    talk: Talk
    sent_at: datetime
    text: str
    answer: str
    opening: str | None = None


class ChatRepository(Protocol):
    async def open(self, learner_id: UUID) -> Talk | None:
        """The conversation they are in."""

    async def written_since(self, learner_id: UUID, since: datetime) -> int:
        """How many messages the learner has written."""

    async def kept(self, idem: Idem) -> Kept | None:
        """The message sent with this key before, if it was. Raises KeyReused if the
        key stood for another one."""

    async def keep(self, learner: Learner, new: NewLines, idem: Idem, now: datetime, *,
                   model: str, review: bool) -> Kept:
        """Stores a message with its answer, in `new.talk` or, if that isn't open (any
        more), in a new one with its prompt. The same key again: what it stored."""

    async def shown(self, learner_id: UUID, tutor: Tutor, limit: int = SHOWN) -> Shown: ...

    async def close_quiet(self, before: datetime) -> int:
        """Ends the conversations without a line since `before`; how many."""

    async def report(self, learner_id: UUID, session_id: UUID, seq: int,
                     reason: Reason) -> bool:
        """Keeps an answer of the tutor's for the team to read. Whether there is one of
        this learner's; a second report changes nothing."""


# ---- What the key keeps ---------------------------------------------------------------

def stored(kept: Kept) -> dict:
    """Where the message and its answer are, never their words: those are forgotten with
    the conversation (app/sessions/forget.py), and a key may stay much longer."""
    return {"session": str(kept.session_id), "message": kept.message.seq,
            "answer": kept.answer.seq}


def kept_of(result: dict, lines: Iterable[Line]) -> Kept:
    """What a key's row points at, with the conversation's lines as they are now (one
    that is forgotten has no words left)."""
    at = {x.seq: x for x in lines}

    def line(name: str, speaker: Speaker) -> Line:
        seq = result[name]
        return at.get(seq) or Line(seq, speaker, "", datetime.now(UTC))
    return Kept(UUID(result["session"]), line("message", "learner"), line("answer", "tutor"))


# ---- Statements -----------------------------------------------------------------------

def _is_open():
    s = TutorSessionRow
    return and_(s.mode == "text", s.ended_at.is_(None))


def open_statement(learner_id: UUID):
    s = TutorSessionRow
    return (select(s.id, s.instructions, s.level)
            .where(s.learner_id == learner_id, _is_open()))


def lines_statement(session_id: UUID):
    t = SessionTurnRow
    return (select(t.seq, t.speaker, t.text, t.created_at)
            .where(t.session_id == session_id).order_by(t.seq))


def kept_statement(learner_id: UUID, result: dict):
    s, t = TutorSessionRow, SessionTurnRow
    return (lines_statement(UUID(result["session"])).join(s, s.id == t.session_id)
            .where(s.learner_id == learner_id,
                   t.seq.in_((result["message"], result["answer"]))))


def written_statement(learner_id: UUID, since: datetime):
    s, t = TutorSessionRow, SessionTurnRow
    return (select(func.count()).select_from(t).join(s, s.id == t.session_id)
            .where(s.learner_id == learner_id, s.mode == "text", t.speaker == "learner",
                   t.created_at >= since))


def _last_line():
    s, t = TutorSessionRow, SessionTurnRow
    return (select(func.max(t.created_at)).where(t.session_id == s.id)
            .correlate(s).scalar_subquery())


def end_statement(learner_id: UUID):
    """Ends their open one, at its last line."""
    s = TutorSessionRow
    return (update(s).where(s.learner_id == learner_id, _is_open())
            .values(ended_at=func.coalesce(_last_line(), s.started_at), end_reason="idle")
            .execution_options(synchronize_session=False))


def close_statement(before: datetime):
    s = TutorSessionRow
    last = func.coalesce(_last_line(), s.started_at)
    return (update(s).where(_is_open(), last <= before)
            .values(ended_at=last, end_reason="idle").returning(s.id)
            .execution_options(synchronize_session=False))


def shown_statement(learner_id: UUID, tutor: Tutor, limit: int):
    """(A forgotten line has no words left, app/sessions/forget.py.)"""
    s, t, r = TutorSessionRow, SessionTurnRow, AnswerReportRow
    reported = (select(r.id).where(r.session_id == t.session_id, r.turn_seq == t.seq)
                .exists().label("reported"))
    return (select(t.session_id, t.seq, t.speaker, t.text, t.created_at, reported,
                   s.ended_at.is_(None).label("open"))
            .join(s, s.id == t.session_id)
            .where(s.learner_id == learner_id, s.mode == "text", t.text != "",
                   s.instructions.startswith(tutor.opening))
            .order_by(s.started_at.desc(), t.seq.desc()).limit(limit))


def findings_statement(learner_id: UUID, session_ids: list[UUID]):
    f = SessionFindingRow
    return (select(f.session_id, f.turn_seq, f.ord, f.kind, f.pattern_key, f.payload,
                   f.confidence, f.rejected)
            .where(f.learner_id == learner_id, f.session_id.in_(session_ids),
                   f.kind.in_(("exchange", "mistake"))))


def report_statement(learner_id: UUID, session_id: UUID, seq: int, reason: Reason):
    s, t, r = TutorSessionRow, SessionTurnRow, AnswerReportRow
    answer = (select(s.learner_id, s.id, t.seq, literal(reason), t.text)
              .join(t, t.session_id == s.id)
              .where(s.id == session_id, s.learner_id == learner_id, t.seq == seq,
                     t.speaker == "tutor", t.text != ""))
    return (pg_insert(r)
            .from_select(["learner_id", "session_id", "turn_seq", "reason", "answer"], answer)
            .on_conflict_do_nothing(index_elements=[r.session_id, r.turn_seq])
            .returning(r.id))


def reported_statement(learner_id: UUID, session_id: UUID, seq: int):
    r = AnswerReportRow
    return select(r.id).where(r.learner_id == learner_id, r.session_id == session_id,
                              r.turn_seq == seq)


def _added(new: NewLines, first: int, now: datetime) -> list[Line]:
    """The lines a message adds, from number `first` on."""
    lines = [("tutor", new.opening, new.sent_at)] if new.opening and first == 0 else []
    lines += [("learner", new.text, new.sent_at), ("tutor", new.answer, now)]
    return [Line(first + i, *line) for i, line in enumerate(lines)]


class SqlChats:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._reads = read_only(sessions)

    async def open(self, learner_id: UUID) -> Talk | None:
        async with self._reads() as db:
            row = (await db.execute(open_statement(learner_id))).first()
            if row is None:
                return None
            lines = (await db.execute(lines_statement(row.id))).all()
        return Talk(row.id, row.instructions or "", tuple(Line(*x) for x in lines), row.level)

    async def written_since(self, learner_id: UUID, since: datetime) -> int:
        async with self._reads() as db:
            return await db.scalar(written_statement(learner_id, since)) or 0

    async def kept(self, idem: Idem) -> Kept | None:
        async with self._reads() as db:
            row = (await db.execute(stored_statement(idem))).first()
            if row is None:
                return None
            if row.fingerprint != idem.fingerprint:
                raise KeyReused(idem.key)
            return await self._kept(db, idem, row.response) if row.response else None

    @staticmethod
    async def _kept(db: AsyncSession, idem: Idem, result: dict) -> Kept:
        rows = (await db.execute(kept_statement(idem.learner_id, result))).all()
        return kept_of(result, (Line(*x) for x in rows))

    async def keep(self, learner: Learner, new: NewLines, idem: Idem, now: datetime, *,
                   model: str, review: bool) -> Kept:
        s = TutorSessionRow
        async with self._sessions() as db, db.begin():
            await db.execute(learner_lock(learner.id))
            if (result := await claim(db, idem)) is not None:
                return await self._kept(db, idem, result)
            session_id = await db.scalar(select(s.id).where(
                s.id == new.talk.id, s.learner_id == learner.id, _is_open())
                .with_for_update())
            if session_id is not None:
                first = 1 + await db.scalar(select(func.max(SessionTurnRow.seq))
                                            .where(SessionTurnRow.session_id == session_id))
            else:
                await db.execute(end_statement(learner.id))
                session_id, first = uuid4(), 0
                await db.execute(insert(s).values(
                    id=session_id, learner_id=learner.id, started_at=new.sent_at,
                    mode="text", model=model, voice="", level=str(learner.level),
                    instructions=new.talk.instructions, billed_seconds=0,
                    analysis_status="pending" if review else None))
            lines = _added(new, first, now)
            await db.execute(insert(SessionTurnRow), [
                {"session_id": session_id, "seq": x.seq, "speaker": x.speaker,
                 "text": x.text, "created_at": x.at} for x in lines])
            kept = Kept(session_id, *lines[-2:])
            await remember(db, idem, stored(kept))
        return kept

    async def shown(self, learner_id: UUID, tutor: Tutor, limit: int = SHOWN) -> Shown:
        async with self._reads() as db:
            rows = (await db.execute(shown_statement(learner_id, tutor, limit))).all()[::-1]
            ids = list(dict.fromkeys(r.session_id for r in rows))
            found = ((await db.execute(findings_statement(learner_id, ids))).all()
                     if ids else [])
        return Shown(
            tuple((r.session_id, Line(r.seq, r.speaker, r.text, r.created_at)) for r in rows),
            bool(rows) and rows[-1].open,
            tuple(FindingRow(f.session_id, f.turn_seq, f.ord, f.kind, f.pattern_key,
                             dict(f.payload or {}), f.confidence, bool(f.rejected))
                  for f in found),
            frozenset((r.session_id, r.seq) for r in rows if r.reported))

    async def close_quiet(self, before: datetime) -> int:
        async with self._sessions() as db, db.begin():
            return len((await db.scalars(close_statement(before))).all())

    async def report(self, learner_id: UUID, session_id: UUID, seq: int,
                     reason: Reason) -> bool:
        async with self._sessions() as db, db.begin():
            made = await db.scalar(report_statement(learner_id, session_id, seq, reason))
            return made is not None or await db.scalar(
                reported_statement(learner_id, session_id, seq)) is not None


# ---- In memory (tests) ----------------------------------------------------------------

@dataclass
class _Stored:
    learner_id: UUID
    talk: Talk
    ended_at: datetime | None = None
    review: bool = False


@dataclass
class InMemoryChats:
    """The same rules over a dict. `findings`: what the analyzer found, by
    conversation (the in-memory memories' own)."""

    keys: InMemoryKeys = field(default_factory=InMemoryKeys)
    findings: dict = field(default_factory=dict)
    talks: dict[UUID, _Stored] = field(default_factory=dict)
    reports: dict[tuple[UUID, int], tuple[Reason, str]] = field(default_factory=dict)
    fail: Exception | None = None

    def _open(self, learner_id: UUID) -> _Stored | None:
        return next((x for x in self.talks.values()
                     if x.learner_id == learner_id and x.ended_at is None), None)

    async def open(self, learner_id: UUID) -> Talk | None:
        if self.fail:
            raise self.fail
        found = self._open(learner_id)
        return found.talk if found else None

    async def written_since(self, learner_id: UUID, since: datetime) -> int:
        return sum(line.speaker == "learner" and line.at >= since
                   for x in self.talks.values() if x.learner_id == learner_id
                   for line in x.talk.lines)

    async def kept(self, idem: Idem) -> Kept | None:
        fingerprint, result = self.keys.rows.get((idem.learner_id, idem.key), (None, None))
        if fingerprint not in (None, idem.fingerprint):
            raise KeyReused(idem.key)
        return self._kept(result) if result is not None else None

    def _kept(self, result: dict) -> Kept:
        found = self.talks.get(UUID(result["session"]))
        return kept_of(result, found.talk.lines if found else ())

    async def keep(self, learner: Learner, new: NewLines, idem: Idem, now: datetime, *,
                   model: str, review: bool) -> Kept:
        if self.fail:
            raise self.fail
        if (result := self.keys.claim(idem)) is not None:
            return self._kept(result)
        mine = self._open(learner.id)
        if mine is None or mine.talk.id != new.talk.id:
            if mine is not None:
                mine.ended_at = mine.talk.lines[-1].at
            talk = Talk(uuid4(), new.talk.instructions, level=learner.level)
            mine = self.talks[talk.id] = _Stored(learner.id, talk, review=review)
        lines = _added(new, len(mine.talk.lines), now)
        mine.talk = replace(mine.talk, lines=(*mine.talk.lines, *lines))
        kept = Kept(mine.talk.id, *lines[-2:])
        self.keys.remember(idem, stored(kept))
        return kept

    async def shown(self, learner_id: UUID, tutor: Tutor, limit: int = SHOWN) -> Shown:
        mine = [x.talk for x in self.talks.values()
                if x.learner_id == learner_id and x.talk.tutor == tutor]
        lines = [(talk.id, line) for talk in mine for line in talk.lines if line.text][-limit:]
        ids = {i for i, _ in lines}
        return Shown(tuple(lines), bool(lines) and self.talks[lines[-1][0]].ended_at is None,
                     tuple(FindingRow(i, f.turn_seq, f.ord, f.kind, f.pattern_key,
                                      dict(f.payload), f.confidence, f.rejected)
                           for i in ids for f in self.findings.get(i, [])),
                     frozenset(k for k in self.reports if k[0] in ids))

    async def close_quiet(self, before: datetime) -> int:
        quiet = [x for x in self.talks.values()
                 if x.ended_at is None and x.talk.lines[-1].at <= before]
        for x in quiet:
            x.ended_at = x.talk.lines[-1].at
        return len(quiet)

    async def report(self, learner_id: UUID, session_id: UUID, seq: int,
                     reason: Reason) -> bool:
        found = self.talks.get(session_id)
        if found is None or found.learner_id != learner_id:
            return False
        line = next((x for x in found.talk.lines
                     if x.seq == seq and x.speaker == "tutor" and x.text), None)
        if line is None:
            return False
        self.reports.setdefault((session_id, seq), (reason, line.text))
        return True


def get_chats() -> ChatRepository:
    return SqlChats(get_sessionmaker())


async def close_quiet_forever(chats: ChatRepository, quiet: timedelta, *,
                              first: float = FIRST_AFTER, every: float = EVERY,
                              now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
    await asyncio.sleep(first)
    while True:
        try:
            if n := await chats.close_quiet(now() - quiet):
                log.info("%d written conversations are over", n)
        except Exception:
            log.warning("ending quiet conversations failed", exc_info=True)
        await asyncio.sleep(every)
