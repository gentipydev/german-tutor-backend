"""Reading and writing what the brain remembers. Each call is one short
transaction on its own session, like app/learners/repository.py, so a live
WebSocket never holds a pooled connection. Writes about one learner take the
same advisory lock, so a review and a word saved mid-session never collide."""

import asyncio
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol
from uuid import UUID

from sqlalchemy import DateTime, and_, cast, func, not_, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.appointments.kept import Rehearsed, is_rehearsal, rehearsed
from app.brain.catalog import OTHER
from app.brain.mastery import OVER_DAYS, MasteryRule, mastered
from app.brain.memory import (
    MAX_WORDS,
    Example,
    LearnerMemory,
    PatternMemory,
    PatternState,
    WordMemory,
    WordState,
    fold_patterns,
    fold_words,
    snapshot,
)
from app.brain.models import LearnerMistakeRow, LearnerWordRow, SessionFindingRow
from app.core.db import get_sessionmaker
from app.core.idempotency import Idem, InMemoryKeys, claim, remember
from app.learners.models import LearnerRow
from app.learners.schemas import DELETED, CefrLevel, Learner, deleted_since, level_alone
from app.say_again.models import Sentence
from app.say_again.repository import add_statement, brought_back_statement
from app.sessions.allowance import Mode
from app.sessions.length import seconds_of
from app.sessions.models import SessionTurnRow, TutorSessionRow
from app.sessions.transcript import Turn
from app.tutor.registry import NICO, Tutor, tutor_of_prompt

SURE = 0.8  # mistakes below this confidence are never folded into memory
MAX_ATTEMPTS = 3
STUCK_AFTER = timedelta(minutes=10)  # a review "running" this long has died
SETTLE_AFTER = timedelta(minutes=2)  # the route starts its own review first
LOST_AFTER = timedelta(hours=3)  # a session never ended: the server died


@dataclass(frozen=True)
class NewWord:
    lemma: str
    pos: str = "other"
    article: str | None = None
    gloss: str | None = None
    source: str = "saved"

    @property
    def key(self) -> str:
        return self.lemma.lower()


@dataclass(frozen=True)
class SavedWord:
    status: Literal["saved", "already"]
    since: datetime | None = None  # for "already": when it was saved


@dataclass(frozen=True)
class Claim:
    learner_id: UUID
    attempts: int


@dataclass(frozen=True)
class StoredFinding:
    id: int
    turn_seq: int
    ord: int
    kind: str
    pattern_key: str | None
    payload: dict[str, Any]
    confidence: float | None
    rejected: bool = False


@dataclass(frozen=True)
class SessionForReview:
    learner: Learner
    turns: list[Turn]
    findings: list[StoredFinding]
    started_at: datetime | None = None
    ended_at: datetime | None = None
    # Whose conversation it was: the one who spoke in it, whoever the learner
    # has chosen since.
    tutor: Tutor = NICO
    # They rehearsed an appointment of their own, or a call (app/appointments/kept.py).
    rehearsal: Rehearsed | None = None
    written: bool = False  # in the chat (app/chat/), not in a call
    mode: Mode = "free"
    level: CefrLevel | None = None  # the learner's as they talked; None: as it is now

    @property
    def learner_then(self) -> Learner:
        """The learner at the level they had as they talked."""
        return (self.learner if self.level is None
                else self.learner.model_copy(update={"level": self.level}))


@dataclass(frozen=True)
class ReviewResult:
    summary: str
    notes: str
    rejected: list[int] = field(default_factory=list)
    # Mistakes the analyzer wasn't sure of and the review is: shown in the
    # notebook (`confirmed` in the finding's payload), never folded into memory.
    confirmed: list[int] = field(default_factory=list)
    # Words whose meaning was wrong, by their finding: the right one.
    meanings: dict[int, str] = field(default_factory=dict)
    # The learner's recap, for their notebook: German at their level, and
    # English. None: the review wrote none.
    recap_de: str | None = None
    recap_en: str | None = None
    # A title for the conversation, and its lines as one reads a dialogue
    # (`Line.stored`, app/notebook/clean.py). None: none was written.
    title_de: str | None = None
    title_en: str | None = None
    clean_lines: list[dict[str, Any]] | None = None
    # The learner's own sentences to say again (app/say_again/).
    sentences: list[Sentence] = field(default_factory=list)

    def without_notes(self) -> "ReviewResult":
        """As it is kept when they have deleted something he knew since the conversation
        began (app/facts/forget.py): he remembers nothing of it but how well they spoke."""
        return replace(self, summary="", notes=level_alone(self.notes))


def tally(findings: list[StoredFinding]) -> tuple[
        dict[str, list[Example]], dict[str, int], list[WordMemory]]:
    """A session's unrejected findings: sure slips per pattern, correct uses
    per pattern, words."""
    slips: dict[str, list[Example]] = {}
    right: dict[str, int] = {}
    words: list[WordMemory] = []
    for f in findings:
        if f.rejected:
            continue
        p = f.payload or {}
        if f.kind == "mistake" and f.pattern_key and (f.confidence or 0) >= SURE:
            slips.setdefault(f.pattern_key, []).append(
                Example(str(p.get("said", "")), str(p.get("correct", ""))))
        elif f.kind == "correct_use" and f.pattern_key:
            right[f.pattern_key] = right.get(f.pattern_key, 0) + 1
        elif f.kind == "word" and p.get("lemma"):
            words.append(WordMemory(
                lemma=str(p["lemma"]), pos=str(p.get("pos") or "other"),
                article=p.get("article"), gloss=p.get("gloss"),
                source=str(p.get("source") or "taught")))
    return slips, right, words


def watched_uses(findings: list[StoredFinding]) -> dict[str, int]:
    """The correct uses of the patterns that were only watched: named in the
    exchanges' own rows (analyzer.findings_of)."""
    out: dict[str, int] = {}
    for f in findings:
        if f.kind == "exchange" and not f.rejected:
            for key in (f.payload or {}).get("right") or ():
                out[str(key)] = out.get(str(key), 0) + 1
    return out


class MemoryRepository(Protocol):
    async def load(self, learner_id: UUID) -> LearnerMemory: ...

    async def watched(self, learner_id: UUID) -> tuple[str, ...]:
        """The patterns a correct use counts for (`LearnerMemory.watched`),
        alone: for a review, which needs nothing else of their memory."""

    async def save_word(
        self, learner_id: UUID, session_id: UUID | None, word: NewWord, *,
        idem: Idem | None = None,
    ) -> SavedWord:
        """Keeps the word for the learner (the tutor's `save_word`, the
        topics' "Merken"). With `idem`, done once: the same key answers with
        the same result."""

    async def plan_call(self, learner_id: UUID, session_id: UUID | None,
                        at: datetime | None, now: datetime) -> None:
        """The learner's next call, agreed in this session (None: cancelled).
        There is only one: any other still to come goes."""

    async def call_question(self, session_id: UUID | None, question: str) -> None:
        """What the tutor asks in the call agreed in this session."""

    async def add_findings(self, session_id: UUID, learner_id: UUID, rows: list) -> None:
        """Findings (app/brain/analyzer.py `Finding`); a row already there is kept."""

    async def claim(self, session_id: UUID) -> Claim | None:
        """Takes a session for review, if it is waiting for one (pending, or
        failed, or running for too long, with attempts left)."""

    async def stale(self, limit: int = 20) -> list[UUID]:
        """Sessions whose review should have happened by now."""

    async def load_session(self, session_id: UUID) -> SessionForReview: ...

    async def set_status(self, session_id: UUID, status: str) -> None: ...

    async def touch(self, session_id: UUID, attempt: int) -> None:
        """A running review's heartbeat: it isn't stuck, so not re-claimed."""

    async def apply_review(self, session_id: UUID, learner_id: UUID,
                           result: ReviewResult, at: datetime, attempt: int,
                           rule: MasteryRule | None) -> bool:
        """In one transaction under the learner's lock: rejects findings,
        folds the rest into their mistakes and words, writes the summary and
        notes, and marks the session done. Only if this review (`attempt`)
        still holds the claim; returns whether it did. `rule`: what it takes to
        master a pattern (`mastery.rule_for`)."""


def stored_word(saved: SavedWord) -> dict:
    """What an idempotency key keeps of a saved word."""
    return {"status": saved.status,
            "since": saved.since.isoformat() if saved.since else None}


def saved_word_of(stored: dict) -> SavedWord:
    since = stored.get("since")
    return SavedWord(stored["status"], datetime.fromisoformat(since) if since else None)


def from_conversations():
    """The words the tutor's memory is about: met in a conversation. A word
    that came with a finished topic alone (source "topic", never seen in a
    conversation) is the notebook's, not something the tutor taught."""
    w = LearnerWordRow
    return or_(w.source != "topic", w.times_seen > 0)


def learner_lock(learner_id: UUID):
    """`SELECT pg_advisory_xact_lock(…)` for one learner's memory."""
    return select(func.pg_advisory_xact_lock(func.hashtextextended(str(learner_id), 0)))


def findings_statement(session_id: UUID, learner_id: UUID, rows: list):
    return (
        pg_insert(SessionFindingRow)
        .values([
            {"session_id": session_id, "learner_id": learner_id, "turn_seq": f.turn_seq,
             "ord": f.ord, "kind": f.kind, "pattern_key": f.pattern_key,
             "payload": f.payload, "confidence": f.confidence, "model": f.model}
            for f in rows
        ])
        .on_conflict_do_nothing(index_elements=["session_id", "turn_seq", "kind", "ord"])
    )


def claim_statement(session_id: UUID, now: datetime):
    s = TutorSessionRow
    return (
        update(s)
        .where(
            s.id == session_id,
            s.analysis_attempts < MAX_ATTEMPTS,
            or_(s.analysis_status.in_(("pending", "failed")),
                and_(s.analysis_status == "running", s.analysis_at < now - STUCK_AFTER)),
        )
        .values(analysis_status="running", analysis_attempts=s.analysis_attempts + 1,
                analysis_at=now)
        .returning(s.learner_id, s.analysis_attempts)
    )


def stale_statement(now: datetime, limit: int):
    s = TutorSessionRow
    over = or_(s.ended_at < now - SETTLE_AFTER,
               # (A written conversation stays open as long as they write.)
               and_(s.ended_at.is_(None), s.started_at < now - LOST_AFTER,
                    s.mode != "text"))
    return (
        select(s.id)
        .where(
            s.analysis_attempts < MAX_ATTEMPTS,
            or_(and_(s.analysis_status.in_(("pending", "failed")), over),
                and_(s.analysis_status == "running", s.analysis_at < now - STUCK_AFTER)),
        )
        .order_by(s.started_at)
        .limit(limit)
    )


def _worth_watching(now: datetime):
    """A pattern a correct use counts for: not mastered in speaking
    (`mastery.mastered`), or due to be looked at again (`_due`)."""
    m = LearnerMistakeRow
    by_evidence = and_(m.resolved_at.is_not(None), m.clean_after.is_not(None),
                       m.clean_after == m.occurrences)
    by_the_old_count = and_(m.resolved_at.is_(None), m.status == "resolved",
                            m.slipped_at.is_(None), m.last_clean_at.is_(None))
    due = func.coalesce(m.recheck_at, m.updated_at + OVER_DAYS.again) <= now
    return or_(not_(or_(by_evidence, by_the_old_count)), due)


def _due(s: PatternState, now: datetime) -> bool:
    """A mastered one is looked at again when its time has come; one mastered
    before that was kept, four weeks after it last changed."""
    at = s.recheck_at or (s.updated_at and s.updated_at + OVER_DAYS.again)
    return at is not None and at <= now


def watched_of(states: Iterable[PatternState], now: datetime) -> tuple[str, ...]:
    """As `watched_statement` answers: the one that slipped last first."""
    mine = [s for s in states if s.key != OTHER and (not mastered(s) or _due(s, now))]
    long_ago = datetime.min.replace(tzinfo=UTC)
    return tuple(s.key for s in sorted(
        mine, key=lambda s: s.last_seen_at or long_ago, reverse=True))


def watched_statement(learner_id: UUID, now: datetime):
    m = LearnerMistakeRow
    return (select(m.pattern_key)
            .where(m.learner_id == learner_id, m.pattern_key != OTHER, _worth_watching(now))
            .order_by(m.last_seen_at.desc()))


def pattern_upsert(learner_id: UUID, s: PatternState):
    values = {
        "occurrences": s.occurrences, "sessions_seen": s.sessions_seen,
        "correct_uses": s.correct_uses, "clean_sessions": s.clean_sessions,
        "status": s.status, "examples": s.examples, "last_seen_at": s.last_seen_at,
        "last_session_id": s.last_session_id, "slipped_at": s.slipped_at,
        "clean_uses": s.clean_uses, "clean_days": s.clean_days,
        "clean_since": s.clean_since, "last_clean_at": s.last_clean_at,
        "clean_after": s.clean_after, "resolved_at": s.resolved_at,
        "recheck_at": s.recheck_at, "counted_at": s.counted_at,
    }
    stmt = pg_insert(LearnerMistakeRow).values(
        learner_id=learner_id, pattern_key=s.key, category=s.key.split(".", 1)[0],
        first_seen_at=s.first_seen_at, **values,
    )
    return stmt.on_conflict_do_update(
        index_elements=[LearnerMistakeRow.learner_id, LearnerMistakeRow.pattern_key],
        set_=values,
    )


def word_upsert(learner_id: UUID, s: WordState):
    stmt = pg_insert(LearnerWordRow).values(
        learner_id=learner_id, lemma=s.lemma, lemma_key=s.lemma.lower(), pos=s.pos,
        article=s.article, gloss=s.gloss, source=s.source, saved_at=s.saved_at,
        times_seen=s.times_seen, first_seen_at=s.first_seen_at,
        last_seen_at=s.last_seen_at, first_session_id=s.first_session_id,
    )
    return stmt.on_conflict_do_update(
        index_elements=[LearnerWordRow.learner_id, LearnerWordRow.lemma_key,
                        LearnerWordRow.pos],
        set_={"article": s.article, "gloss": s.gloss, "times_seen": s.times_seen,
              "last_seen_at": s.last_seen_at},
    )


def save_word_statement(learner_id: UUID, session_id: UUID | None, word: NewWord,
                        now: datetime):
    stmt = pg_insert(LearnerWordRow).values(
        learner_id=learner_id, lemma=word.lemma, lemma_key=word.key, pos=word.pos,
        article=word.article, gloss=word.gloss, source="saved", saved_at=now,
        times_seen=1, first_seen_at=now, last_seen_at=now, first_session_id=session_id,
    )
    return stmt.on_conflict_do_update(
        index_elements=[LearnerWordRow.learner_id, LearnerWordRow.lemma_key,
                        LearnerWordRow.pos],
        set_={  # times_seen counts sessions, and the review counts this one
            "saved_at": now,
            "source": "saved",
            "last_seen_at": now,
            "article": func.coalesce(LearnerWordRow.article, stmt.excluded.article),
            "gloss": func.coalesce(LearnerWordRow.gloss, stmt.excluded.gloss),
        },
    )


def totals_statement(learner_id: UUID):
    """How many conversations and how long, and which of them the tutor is never quoted from
    later: a rehearsal of their own appointment ("Nico merkt sich nur den Tag, nicht, was im
    Brief steht"), and what they said before they deleted something he knew ("Was du löschst,
    weiß Nico nicht mehr"). In the learner's notebook all of it stays."""
    s = TutorSessionRow
    deleted = cast(LearnerRow.edited_at[DELETED].astext, DateTime(timezone=True))
    return (select(func.count(), func.coalesce(func.sum(seconds_of()), 0),
                   func.array_agg(s.id).filter(or_(is_rehearsal(), s.started_at <= deleted)))
            .join(LearnerRow, LearnerRow.id == s.learner_id)
            .where(s.learner_id == learner_id))


def drop_calls_statement(learner_id: UUID, now: datetime):
    s = TutorSessionRow
    return (update(s).where(s.learner_id == learner_id, s.next_call_at > now)
            .values(next_call_at=None, next_question=None))


class SqlMemoryRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def load(self, learner_id: UUID) -> LearnerMemory:
        now = datetime.now(UTC)
        async with self._sessions() as db:
            mistakes = (await db.scalars(
                select(LearnerMistakeRow)
                .where(LearnerMistakeRow.learner_id == learner_id,
                       or_(LearnerMistakeRow.status.in_(("active", "improving")),
                           _worth_watching(now)))
                .order_by(LearnerMistakeRow.last_seen_at.desc())
                .limit(40)
            )).all()
            sessions, seconds, unquoted = (
                await db.execute(totals_statement(learner_id))).one()
            unquoted = frozenset(unquoted or ())
            words = (await db.scalars(
                select(LearnerWordRow)
                .where(LearnerWordRow.learner_id == learner_id, from_conversations(),
                       or_(LearnerWordRow.first_session_id.is_(None),
                           LearnerWordRow.first_session_id.not_in(unquoted)))
                .order_by(LearnerWordRow.last_seen_at.desc())
                .limit(MAX_WORDS)
            )).all()
            word_count = await db.scalar(
                select(func.count()).select_from(LearnerWordRow)
                .where(LearnerWordRow.learner_id == learner_id, from_conversations())
            )
            last = (await db.execute(
                select(TutorSessionRow.summary, TutorSessionRow.started_at)
                .where(TutorSessionRow.learner_id == learner_id,
                       TutorSessionRow.summary.is_not(None))
                .order_by(TutorSessionRow.started_at.desc())
                .limit(1)
            )).first()
            say_again = await db.scalar(brought_back_statement(learner_id, unquoted))
        return snapshot(
            [pattern_of(r, unquoted) for r in mistakes],
            [word_of(r) for r in words],
            word_count=word_count or 0,
            sessions=sessions or 0,
            seconds=float(seconds or 0),
            last_summary=last.summary if last else None,
            last_summary_at=last.started_at if last else None,
            watched=watched_of([state_of(r) for r in mistakes], now),
            say_again=say_again,
        )

    async def watched(self, learner_id: UUID) -> tuple[str, ...]:
        async with self._sessions() as db:
            return tuple((await db.scalars(
                watched_statement(learner_id, datetime.now(UTC)))).all())

    async def save_word(
        self, learner_id: UUID, session_id: UUID | None, word: NewWord, *,
        idem: Idem | None = None,
    ) -> SavedWord:
        now = datetime.now(UTC)
        async with self._sessions() as db, db.begin():
            await db.execute(learner_lock(learner_id))
            if (stored := await claim(db, idem)) is not None:
                return saved_word_of(stored)
            saved_at = await db.scalar(
                select(LearnerWordRow.saved_at).where(
                    LearnerWordRow.learner_id == learner_id,
                    LearnerWordRow.lemma_key == word.key,
                    LearnerWordRow.pos == word.pos,
                )
            )
            if saved_at is not None:
                result = SavedWord("already", saved_at)
            else:
                await db.execute(save_word_statement(learner_id, session_id, word, now))
                result = SavedWord("saved", now)
            await remember(db, idem, stored_word(result))
        return result

    async def plan_call(self, learner_id: UUID, session_id: UUID | None,
                        at: datetime | None, now: datetime) -> None:
        s = TutorSessionRow
        async with self._sessions() as db, db.begin():
            await db.execute(drop_calls_statement(learner_id, now))
            if at is not None and session_id is not None:
                await db.execute(
                    update(s).where(s.id == session_id, s.learner_id == learner_id)
                    .values(next_call_at=at, next_question=None))

    async def call_question(self, session_id: UUID | None, question: str) -> None:
        s = TutorSessionRow
        async with self._sessions() as db, db.begin():
            await db.execute(update(s)
                             .where(s.id == session_id, s.next_call_at.is_not(None))
                             .values(next_question=question))

    async def add_findings(self, session_id: UUID, learner_id: UUID, rows: list) -> None:
        if not rows:
            return
        async with self._sessions() as db, db.begin():
            await db.execute(findings_statement(session_id, learner_id, rows))

    async def claim(self, session_id: UUID) -> Claim | None:
        async with self._sessions() as db, db.begin():
            row = (await db.execute(claim_statement(session_id, datetime.now(UTC)))).first()
        return Claim(row.learner_id, row.analysis_attempts) if row else None

    async def stale(self, limit: int = 20) -> list[UUID]:
        async with self._sessions() as db:
            return list((await db.scalars(stale_statement(datetime.now(UTC), limit))).all())

    async def load_session(self, session_id: UUID) -> SessionForReview:
        async with self._sessions() as db:
            session = await db.get(TutorSessionRow, session_id)
            if session is None:
                raise LookupError(session_id)
            learner = await db.get(LearnerRow, session.learner_id)
            turns = (await db.scalars(
                select(SessionTurnRow).where(SessionTurnRow.session_id == session_id)
                .order_by(SessionTurnRow.seq)
            )).all()
            findings = (await db.scalars(
                select(SessionFindingRow).where(SessionFindingRow.session_id == session_id)
                .order_by(SessionFindingRow.turn_seq, SessionFindingRow.kind,
                          SessionFindingRow.ord)
            )).all()
        return SessionForReview(
            learner=Learner.model_validate(learner) if learner else Learner(
                id=session.learner_id),
            turns=[Turn(t.seq, t.speaker, t.text, t.start_ms, t.end_ms) for t in turns],
            findings=[stored_of(f) for f in findings],
            started_at=session.started_at, ended_at=session.ended_at,
            tutor=tutor_of_prompt(session.instructions),
            rehearsal=rehearsed(session.mission_result),
            written=session.mode == "text", mode=session.mode,
            level=CefrLevel(session.level),
        )

    async def set_status(self, session_id: UUID, status: str) -> None:
        async with self._sessions() as db, db.begin():
            await db.execute(
                update(TutorSessionRow).where(TutorSessionRow.id == session_id)
                .values(analysis_status=status, analysis_at=func.now())
            )

    async def touch(self, session_id: UUID, attempt: int) -> None:
        async with self._sessions() as db, db.begin():
            await db.execute(
                update(TutorSessionRow)
                .where(TutorSessionRow.id == session_id,
                       TutorSessionRow.analysis_status == "running",
                       TutorSessionRow.analysis_attempts == attempt)
                .values(analysis_at=func.now())
            )

    async def apply_review(self, session_id: UUID, learner_id: UUID,
                           result: ReviewResult, at: datetime, attempt: int,
                           rule: MasteryRule | None) -> bool:
        async with self._sessions() as db, db.begin():
            await db.execute(learner_lock(learner_id))
            # Still ours? A review that ran so long that it was claimed again
            # must not fold the same session a second time.
            owned = (await db.execute(
                select(TutorSessionRow.started_at)
                .where(TutorSessionRow.id == session_id,
                       TutorSessionRow.analysis_status == "running",
                       TutorSessionRow.analysis_attempts == attempt)
                .with_for_update()
            )).first()
            if owned is None:
                return False
            if deleted_since(await db.scalar(select(LearnerRow.edited_at).where(
                    LearnerRow.id == learner_id)) or {}, owned.started_at):
                result = result.without_notes()
            if result.rejected:
                await db.execute(
                    update(SessionFindingRow)
                    .where(SessionFindingRow.session_id == session_id,
                           SessionFindingRow.id.in_(result.rejected))
                    .values(rejected=True)
                )
            # Read again under the lock: what counts is what is there now.
            rows = (await db.scalars(
                select(SessionFindingRow).where(SessionFindingRow.session_id == session_id,
                                                SessionFindingRow.rejected.is_(False))
            )).all()
            for r in rows:
                r.payload = _reviewed(r.id, r.payload, result)
            found = [stored_of(r) for r in rows]
            (slips, right, words), also = tally(found), watched_uses(found)
            keys = set(slips) | set(right) | set(also)
            if keys:
                current = (await db.scalars(
                    select(LearnerMistakeRow).where(
                        LearnerMistakeRow.learner_id == learner_id,
                        LearnerMistakeRow.pattern_key.in_(keys))
                )).all()
                states = {r.pattern_key: state_of(r) for r in current}
                fold_patterns(states, slips, right, session_id=session_id, at=at,
                              spoken_at=owned.started_at, rule=rule, also=also)
                for s in states.values():
                    if s.changed:
                        await db.execute(pattern_upsert(learner_id, s))
            if words:
                wanted = {(w.lemma.lower(), w.pos) for w in words}
                current_words = (await db.scalars(
                    select(LearnerWordRow).where(
                        LearnerWordRow.learner_id == learner_id,
                        tuple_(LearnerWordRow.lemma_key, LearnerWordRow.pos).in_(wanted))
                )).all()
                word_states = {(r.lemma_key, r.pos): word_state_of(r) for r in current_words}
                fold_words(word_states, words, session_id=session_id, at=at)
                for s in word_states.values():
                    if s.changed:
                        await db.execute(word_upsert(learner_id, s))
            if result.sentences:
                await db.execute(add_statement(session_id, learner_id, result.sentences))
            await db.execute(
                update(TutorSessionRow).where(TutorSessionRow.id == session_id)
                .values(summary=result.summary, notes_for_next_time=result.notes,
                        recap_de=result.recap_de, recap_en=result.recap_en,
                        title_de=result.title_de, title_en=result.title_en,
                        clean_lines=result.clean_lines,
                        analysis_status="done", analysis_at=func.now())
            )
        return True


def _reviewed(finding: int, payload: dict | None, result: ReviewResult) -> dict | None:
    """A finding's payload with what the review has said about it."""
    if finding in result.confirmed:
        return dict(payload or {}) | {"confirmed": True}
    if finding in result.meanings:
        return dict(payload or {}) | {"gloss": result.meanings[finding]}
    return payload


def stored_of(row: SessionFindingRow) -> StoredFinding:
    return StoredFinding(row.id, row.turn_seq, row.ord, row.kind, row.pattern_key,
                         dict(row.payload or {}), row.confidence, row.rejected)


def state_of(row: LearnerMistakeRow) -> PatternState:
    return PatternState(
        key=row.pattern_key, occurrences=row.occurrences, sessions_seen=row.sessions_seen,
        correct_uses=row.correct_uses, clean_sessions=row.clean_sessions, status=row.status,
        examples=list(row.examples or []), first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at, last_session_id=row.last_session_id,
        slipped_at=row.slipped_at, clean_uses=row.clean_uses, clean_days=row.clean_days,
        clean_since=row.clean_since, last_clean_at=row.last_clean_at,
        clean_after=row.clean_after, resolved_at=row.resolved_at,
        recheck_at=row.recheck_at, counted_at=row.counted_at, updated_at=row.updated_at,
    )


def word_state_of(row: LearnerWordRow) -> WordState:
    return WordState(
        lemma=row.lemma, pos=row.pos, article=row.article, gloss=row.gloss,
        source=row.source, saved_at=row.saved_at, times_seen=row.times_seen,
        first_seen_at=row.first_seen_at, last_seen_at=row.last_seen_at,
        first_session_id=row.first_session_id,
    )


def quoted(examples: Iterable[Any], unquoted: Collection[UUID]) -> tuple[Example, ...]:
    """The examples of a mistake, as `fold_patterns` keeps them, but for those conversations'
    and those of an exam letter ("letter", app/letters/repository.py): what stands there is
    made up for the task, not their life."""
    never = {str(i) for i in unquoted}
    return tuple(Example(str(e.get("said", "")), str(e.get("correct", "")))
                 for e in examples if isinstance(e, dict) and not e.get("letter")
                 and e.get("session_id") not in never)


def pattern_of(row: LearnerMistakeRow, unquoted: Collection[UUID] = ()) -> PatternMemory:
    return PatternMemory(
        key=row.pattern_key, occurrences=row.occurrences, sessions_seen=row.sessions_seen,
        status=row.status, examples=quoted(row.examples or (), unquoted),
        last_seen_at=row.last_seen_at,
    )


def word_of(row: LearnerWordRow) -> WordMemory:
    return WordMemory(
        lemma=row.lemma, pos=row.pos, article=row.article, gloss=row.gloss,
        source=row.source, saved_at=row.saved_at, last_seen_at=row.last_seen_at,
    )


class InMemoryMemories:
    """The same, kept in memory: for tests and the live probe. Patterns and
    words may be given as the frozen memory types (seeding) or as states."""

    def __init__(self) -> None:
        self.patterns: dict[UUID, dict[str, PatternMemory | PatternState]] = {}
        self.words: dict[UUID, dict[tuple[str, str], WordMemory | WordState]] = {}
        self.sessions: dict[UUID, tuple[int, float]] = {}  # count, seconds
        self.summaries: dict[UUID, tuple[str, datetime]] = {}
        self.fail: Exception | None = None
        self.delay = 0.0
        self.saved: list[tuple[UUID, UUID | None, NewWord]] = []
        self.findings: dict[UUID, list[StoredFinding]] = {}  # session id -> rows
        self.reviews: dict[UUID, dict[str, Any]] = {}  # session id -> its review state
        self.calls: dict[UUID, tuple[datetime, str | None]] = {}  # learner -> next call
        self._ids = 0
        self.keys = InMemoryKeys()

    async def _wait(self) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise self.fail

    async def load(self, learner_id: UUID) -> LearnerMemory:
        await self._wait()
        # (As `totals_statement` names them, but for what was deleted since.)
        unquoted = [i for i, r in self.reviews.items() if r["rehearsal"]]
        theirs = [w for w in self.words.get(learner_id, {}).values() if not _topic_only(w)]
        words = [_word_memory(w) for w in theirs
                 if getattr(w, "first_session_id", None) not in unquoted]
        count, seconds = self.sessions.get(learner_id, (0, 0.0))
        summary = self.summaries.get(learner_id)
        return snapshot(
            [_pattern_memory(p, unquoted) for p in self.patterns.get(learner_id, {}).values()],
            words, word_count=len(theirs), sessions=count, seconds=seconds,
            last_summary=summary[0] if summary else None,
            last_summary_at=summary[1] if summary else None,
            watched=self._watched(learner_id),
        )

    def _watched(self, learner_id: UUID) -> tuple[str, ...]:
        return watched_of(map(_pattern_state, self.patterns.get(learner_id, {}).values()),
                          datetime.now(UTC))

    async def plan_call(self, learner_id: UUID, session_id: UUID | None,
                        at: datetime | None, now: datetime) -> None:
        await self._wait()
        self.calls.pop(learner_id, None)
        if at is not None:
            self.calls[learner_id] = (at, None)

    async def call_question(self, session_id: UUID | None, question: str) -> None:
        await self._wait()
        for learner_id, (at, _) in self.calls.items():
            self.calls[learner_id] = (at, question)

    async def watched(self, learner_id: UUID) -> tuple[str, ...]:
        await self._wait()
        return self._watched(learner_id)

    async def save_word(
        self, learner_id: UUID, session_id: UUID | None, word: NewWord, *,
        idem: Idem | None = None,
    ) -> SavedWord:
        await self._wait()
        if (stored := self.keys.claim(idem)) is not None:
            return saved_word_of(stored)
        result = self._save_word(learner_id, session_id, word)
        self.keys.remember(idem, stored_word(result))
        return result

    def _save_word(self, learner_id: UUID, session_id: UUID | None,
                   word: NewWord) -> SavedWord:
        now = datetime.now(UTC)
        words = self.words.setdefault(learner_id, {})
        old = words.get((word.key, word.pos))
        old = _word_state(old) if old is not None else None
        if old is not None and old.saved_at is not None:
            return SavedWord("already", old.saved_at)
        if old is None:
            old = WordState(lemma=word.lemma, pos=word.pos, article=word.article,
                            gloss=word.gloss, first_seen_at=now, first_session_id=session_id)
        else:
            old.article, old.gloss = old.article or word.article, old.gloss or word.gloss
        old.source, old.saved_at, old.last_seen_at = "saved", now, now
        old.times_seen = max(old.times_seen, 1)
        words[(word.key, word.pos)] = old
        self.saved.append((learner_id, session_id, word))
        return SavedWord("saved", now)

    def add_topic_words(self, learner_id: UUID, topic_id: str, words: list,
                        now: datetime) -> None:
        """A finished topic's words (app/topics `Word`s), as
        `topic_words_statement` writes them: a new one as coming from the
        topic; one already there keeps its history and gains the topic."""
        mine = self.words.setdefault(learner_id, {})
        for word in words:
            key = (word.de.lower(), word.pos)
            old = mine.get(key)
            if old is None:
                mine[key] = WordState(
                    lemma=word.de, pos=word.pos, article=word.article, gloss=word.en[:80],
                    source="topic", times_seen=0, first_seen_at=now, last_seen_at=now,
                    topic_id=topic_id)
                continue
            state = _word_state(old)
            state.times_seen = getattr(old, "times_seen", 1)
            state.topic_id = getattr(old, "topic_id", None) or topic_id
            state.article = state.article or word.article
            state.gloss = state.gloss or word.en[:80]
            mine[key] = state

    async def add_findings(self, session_id: UUID, learner_id: UUID, rows: list) -> None:
        await self._wait()
        kept = self.findings.setdefault(session_id, [])
        have = {(f.turn_seq, f.kind, f.ord) for f in kept}
        for f in rows:
            if (f.turn_seq, f.kind, f.ord) in have:
                continue
            self._ids += 1
            kept.append(StoredFinding(self._ids, f.turn_seq, f.ord, f.kind, f.pattern_key,
                                      dict(f.payload), f.confidence))

    # ---- The review ---------------------------------------------------------------

    def add_session(self, session_id: UUID, learner: Learner, turns: list[Turn], *,
                    status: str | None = "pending", attempts: int = 0,
                    started_at: datetime | None = None,
                    ended_at: datetime | None = None, tutor: Tutor = NICO,
                    rehearsal: Rehearsed | None = None, written: bool = False,
                    mode: Mode = "free") -> None:
        now = datetime.now(UTC)
        self.reviews[session_id] = {
            "learner": learner, "turns": list(turns), "status": status,
            "attempts": attempts, "at": None, "started_at": started_at or now,
            "ended_at": ended_at, "summary": None, "notes": None,
            "recap_de": None, "recap_en": None, "title_de": None, "title_en": None,
            "clean_lines": None, "tutor": tutor, "rehearsal": rehearsal,
            "written": written, "mode": "text" if written else mode,
        }

    async def claim(self, session_id: UUID) -> Claim | None:
        await self._wait()
        r = self.reviews.get(session_id)
        now = datetime.now(UTC)
        if r is None or r["attempts"] >= MAX_ATTEMPTS:
            return None
        if not (r["status"] in ("pending", "failed")
                or (r["status"] == "running" and r["at"] < now - STUCK_AFTER)):
            return None
        r.update(status="running", attempts=r["attempts"] + 1, at=now)
        return Claim(r["learner"].id, r["attempts"])

    async def stale(self, limit: int = 20) -> list[UUID]:
        await self._wait()
        now = datetime.now(UTC)
        out = []
        for sid, r in sorted(self.reviews.items(), key=lambda kv: kv[1]["started_at"]):
            if r["attempts"] >= MAX_ATTEMPTS:
                continue
            ended = r["ended_at"]
            over = (ended is not None and ended < now - SETTLE_AFTER) or (
                ended is None and r["started_at"] < now - LOST_AFTER)
            if (r["status"] in ("pending", "failed") and over) or (
                    r["status"] == "running" and r["at"] < now - STUCK_AFTER):
                out.append(sid)
        return out[:limit]

    async def load_session(self, session_id: UUID) -> SessionForReview:
        await self._wait()
        r = self.reviews[session_id]
        return SessionForReview(r["learner"], list(r["turns"]),
                                list(self.findings.get(session_id, [])),
                                r["started_at"], r["ended_at"], r["tutor"],
                                r["rehearsal"], r["written"], r["mode"])

    async def set_status(self, session_id: UUID, status: str) -> None:
        await self._wait()
        self.reviews[session_id].update(status=status, at=datetime.now(UTC))

    async def touch(self, session_id: UUID, attempt: int) -> None:
        await self._wait()
        r = self.reviews[session_id]
        if r["status"] == "running" and r["attempts"] == attempt:
            r["at"] = datetime.now(UTC)

    async def apply_review(self, session_id: UUID, learner_id: UUID,
                           result: ReviewResult, at: datetime, attempt: int,
                           rule: MasteryRule | None) -> bool:
        await self._wait()
        r = self.reviews[session_id]
        if r["status"] != "running" or r["attempts"] != attempt:
            return False
        if deleted_since(r["learner"].edited_at, r["started_at"]):
            result = result.without_notes()
        rows = self.findings.get(session_id, [])
        rows[:] = [replace(f, rejected=True) if f.id in result.rejected else
                   replace(f, payload=_reviewed(f.id, f.payload, result)) for f in rows]
        slips, right, words = tally(rows)
        states = {k: _pattern_state(v) for k, v in self.patterns.get(learner_id, {}).items()}
        fold_patterns(states, slips, right, session_id=session_id, at=at,
                      spoken_at=r["started_at"], rule=rule, also=watched_uses(rows))
        for s in states.values():
            if s.changed:
                s.updated_at, s.changed = datetime.now(UTC), False
        self.patterns[learner_id] = dict(states)
        word_states = {k: _word_state(v) for k, v in self.words.get(learner_id, {}).items()}
        fold_words(word_states, words, session_id=session_id, at=at)
        self.words[learner_id] = dict(word_states)
        self.reviews[session_id].update(summary=result.summary, notes=result.notes,
                                        recap_de=result.recap_de, recap_en=result.recap_en,
                                        title_de=result.title_de, title_en=result.title_en,
                                        clean_lines=result.clean_lines,
                                        sentences=result.sentences,
                                        status="done", at=datetime.now(UTC))
        return True


def _pattern_state(x: PatternMemory | PatternState) -> PatternState:
    if isinstance(x, PatternState):
        return x
    return PatternState(
        key=x.key, occurrences=x.occurrences, sessions_seen=x.sessions_seen, status=x.status,
        examples=[{"said": e.said, "correct": e.correct} for e in x.examples],
        first_seen_at=x.last_seen_at, last_seen_at=x.last_seen_at,
    )


def _pattern_memory(x: PatternMemory | PatternState,
                    unquoted: Collection[UUID] = ()) -> PatternMemory:
    if isinstance(x, PatternMemory):
        return x
    return PatternMemory(
        key=x.key, occurrences=x.occurrences, sessions_seen=x.sessions_seen, status=x.status,
        examples=quoted(x.examples, unquoted), last_seen_at=x.last_seen_at,
    )


def _word_state(x: WordMemory | WordState) -> WordState:
    if isinstance(x, WordState):
        return x
    return WordState(lemma=x.lemma, pos=x.pos, article=x.article, gloss=x.gloss,
                     source=x.source, saved_at=x.saved_at, times_seen=1,
                     first_seen_at=x.last_seen_at, last_seen_at=x.last_seen_at)


def _word_memory(x: WordMemory | WordState) -> WordMemory:
    if isinstance(x, WordMemory):
        return x
    return WordMemory(lemma=x.lemma, pos=x.pos, article=x.article, gloss=x.gloss,
                      source=x.source, saved_at=x.saved_at, last_seen_at=x.last_seen_at)


def _topic_only(x: WordMemory | WordState) -> bool:
    """A word that came with a topic and was never met in a conversation."""
    return x.source == "topic" and getattr(x, "times_seen", 1) == 0


def get_memory_repo() -> MemoryRepository:
    return SqlMemoryRepository(get_sessionmaker())
