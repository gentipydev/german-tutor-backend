"""Reading what the notebook shows. Read-only: each call is one short session
without a transaction (app/core/db.py `read_only`), and the overview's
independent statements run at once (`concurrently`). Every statement names the learner, so a
learner only ever reads their own rows (tests/test_notebook_sql.py compiles
each one and checks).

The SQL only selects. What the learner sees of it (levels, groups, order,
statuses, recaps) is decided in app/notebook/rules.py, tested without a
database."""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Protocol
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.brain.models import LearnerMistakeRow, LearnerWordRow, SessionFindingRow
from app.brain.repository import LOST_AFTER
from app.core.db import concurrently, get_sessionmaker, read_only
from app.sessions.length import lasted, seconds_of
from app.sessions.models import SessionTurnRow, TutorSessionRow, session_tutor
from app.tutor.registry import TutorId

# A conversation that ended this recently may still be being reviewed: the
# app looks again every few seconds while one is (rules.reviewing_now).
REVIEWING_WINDOW = timedelta(minutes=10)

# A word saved this long after a conversation ended still belongs to it: the
# desk reports a save that lands just after the end (app/brain/desk.py).
SAVE_GRACE = timedelta(minutes=2)

# A session with no end yet whose last turn is this recent has most likely
# just ended: the route writes ended_at only once the brain has stopped.
JUST_ENDED = timedelta(minutes=2)


# ---- Rows, as plain data ------------------------------------------------------------

@dataclass(frozen=True)
class SessionRow:
    """A `tutor_sessions` row, as the notebook needs it."""

    id: UUID
    started_at: datetime
    ended_at: datetime | None = None
    billed_seconds: float | None = None
    status: str | None = None  # analysis_status; None: the brain was off
    attempts: int = 0
    analysis_at: datetime | None = None
    recap_de: str | None = None
    recap_en: str | None = None
    title_de: str | None = None
    title_en: str | None = None
    # When its newest turn was written: only read for open sessions, to tell
    # a call that just ended (its end is written a few seconds later) from
    # one whose server died.
    last_turn_at: datetime | None = None
    tutor: TutorId = TutorId.NICO  # whose conversation it was
    written: bool = False  # in the chat (app/chat/), not in a call


@dataclass(frozen=True)
class WordRow:
    id: int
    lemma: str
    pos: str
    article: str | None
    gloss: str | None
    source: str  # taught, asked, saved (saving overwrites it) or topic
    saved_at: datetime | None
    times_seen: int
    first_seen_at: datetime
    last_seen_at: datetime
    first_session_id: UUID | None
    tutor: TutorId = TutorId.NICO  # who they first met it with
    topic_id: str | None = None  # the topic it belongs to


@dataclass(frozen=True)
class MistakeRow:
    key: str
    status: str  # active, improving or resolved
    occurrences: int
    sessions_seen: int
    correct_uses: int
    clean_sessions: int
    last_seen_at: datetime
    updated_at: datetime
    examples: tuple[dict[str, Any], ...] = ()  # oldest first, as stored
    # The evidence since the last slip (app/brain/mastery.py), and when the old
    # count last changed.
    clean_uses: int = 0
    clean_days: int = 0
    resolved_at: datetime | None = None
    slipped_at: datetime | None = None
    last_clean_at: datetime | None = None
    clean_after: int | None = None
    counted_at: datetime | None = None


@dataclass(frozen=True)
class FindingRow:
    session_id: UUID
    turn_seq: int
    ord: int
    kind: str  # exchange, mistake, word or correct_use
    pattern_key: str | None
    payload: dict[str, Any]
    confidence: float | None
    rejected: bool


@dataclass(frozen=True)
class TurnRow:
    seq: int
    speaker: str  # tutor or learner
    text: str
    # When it was said; none for what was written.
    start_ms: int | None = None
    end_ms: int | None = None

    @property
    def seqs(self) -> tuple[int, ...]:
        """It is a line by itself (`Line`, app/notebook/clean.py)."""
        return (self.seq,)


@dataclass(frozen=True)
class SavedWordRow:
    """A word the learner asked Nico to keep during a conversation."""

    session_id: UUID
    lemma: str
    pos: str
    article: str | None
    gloss: str | None
    saved_at: datetime


@dataclass(frozen=True)
class Overview:
    conversations: int
    seconds: float
    words: int
    saved: int
    latest: SessionRow | None  # the newest conversation
    latest_done: SessionRow | None  # the newest one whose review is done
    recent: list[SessionRow]  # conversations that ended lately, or haven't yet
    mistakes: list[MistakeRow]


@dataclass(frozen=True)
class WordTalk:
    """The conversation a word was first met in."""

    title: str | None  # in German
    # As the page shows it (app/brain/clean_copy.py); None: a rough or a forgotten one.
    clean_lines: list[dict[str, Any]] | None = None
    findings: list[FindingRow] = field(default_factory=list)


@dataclass(frozen=True)
class Words:
    rows: list[WordRow]  # up to limit + 1: one more means there is a next page
    latest_id: UUID | None  # the newest reviewed conversation, for "new"
    talks: dict[UUID, WordTalk] = field(default_factory=dict)  # by their first_session_id


@dataclass(frozen=True)
class Conversations:
    rows: list[SessionRow]  # up to limit + 1
    findings: list[FindingRow]  # the page's mistakes and words
    saved: list[SavedWordRow]  # words saved during the page's conversations


@dataclass(frozen=True)
class Conversation:
    session: SessionRow
    turns: list[TurnRow]
    findings: list[FindingRow]  # every kind, exchanges included
    saved: list[SavedWordRow]
    # The turns as one reads a dialogue, written once after the call
    # (`Line.stored`, app/notebook/clean.py); None: there is no such version.
    clean_lines: list[dict[str, Any]] | None = None


class NotebookRepository(Protocol):
    async def overview(self, learner_id: UUID, now: datetime) -> Overview: ...
    async def words(self, learner_id: UUID, *, saved_only: bool, limit: int,
                    before: tuple[datetime, int] | None) -> Words: ...
    async def mistakes(self, learner_id: UUID) -> list[MistakeRow]: ...
    async def conversations(self, learner_id: UUID, *, limit: int,
                            before: tuple[datetime, UUID] | None) -> Conversations: ...
    async def conversation(self, learner_id: UUID,
                           session_id: UUID) -> Conversation | None: ...


# ---- Statements -------------------------------------------------------------------

def _is_conversation():
    """A session is a conversation once the learner said something in it:
    connection failures and empty sessions never show."""
    t = TutorSessionRow
    turn = SessionTurnRow
    return (select(turn.id)
            .where(turn.session_id == t.id, turn.speaker == "learner")
            .exists())


def _session_columns() -> tuple:
    s = TutorSessionRow
    return (s.id, s.started_at, s.ended_at, s.billed_seconds, s.analysis_status,
            s.analysis_attempts, s.analysis_at, s.recap_de, s.recap_en, s.title_de,
            s.title_en, s.mode)


def totals_statement(learner_id: UUID):
    """How many conversations, and how long they were in all (app/sessions/length.py)."""
    s = TutorSessionRow
    return (select(func.count(), func.coalesce(func.sum(seconds_of()), 0))
            .select_from(s)
            .where(s.learner_id == learner_id, _is_conversation()))


def word_totals_statement(learner_id: UUID):
    w = LearnerWordRow
    return (select(func.count(), func.count(w.saved_at))
            .select_from(w)
            .where(w.learner_id == learner_id))


def latest_statement(learner_id: UUID, *, done: bool = False):
    """The newest conversation; with `done`, the newest reviewed one."""
    s = TutorSessionRow
    q = select(*_session_columns()).where(s.learner_id == learner_id, _is_conversation())
    if done:
        q = q.where(s.analysis_status == "done")
    return q.order_by(s.started_at.desc(), s.id.desc()).limit(1)


def recent_statement(learner_id: UUID, now: datetime):
    """Conversations that ended within the reviewing window, and those with no
    end yet (live, just ended, or their server died), with their last turn's
    time."""
    s, t = TutorSessionRow, SessionTurnRow
    last_turn = (select(func.max(t.created_at)).where(t.session_id == s.id)
                 .scalar_subquery().label("last_turn_at"))
    return (select(*_session_columns(), last_turn)
            .where(s.learner_id == learner_id, _is_conversation(),
                   or_(s.ended_at >= now - REVIEWING_WINDOW,
                       and_(s.ended_at.is_(None), s.started_at >= now - LOST_AFTER))))


def mistakes_statement(learner_id: UUID):
    m = LearnerMistakeRow
    return (select(m.pattern_key, m.status, m.occurrences, m.sessions_seen,
                   m.correct_uses, m.clean_sessions, m.last_seen_at, m.updated_at,
                   m.examples, m.clean_uses, m.clean_days, m.resolved_at,
                   m.slipped_at, m.last_clean_at, m.clean_after, m.counted_at)
            .where(m.learner_id == learner_id))


def words_statement(learner_id: UUID, *, saved_only: bool, limit: int,
                    before: tuple[datetime, int] | None):
    """Newest first, by when they last came up; keyset paging on
    (last_seen_at, id), along the index learner_words_recent."""
    w = LearnerWordRow
    q = (select(w.id, w.lemma, w.pos, w.article, w.gloss, w.source, w.saved_at,
                w.times_seen, w.first_seen_at, w.last_seen_at, w.first_session_id,
                w.topic_id)
         .where(w.learner_id == learner_id))
    if saved_only:
        q = q.where(w.saved_at.is_not(None))
    if before is not None:
        q = q.where(tuple_(w.last_seen_at, w.id) < tuple_(*before))
    return q.order_by(w.last_seen_at.desc(), w.id.desc()).limit(limit + 1)


def conversations_statement(learner_id: UUID, *, limit: int,
                            before: tuple[datetime, UUID] | None):
    """Newest first; keyset paging on (started_at, id), along the index
    tutor_sessions_learner_started."""
    s = TutorSessionRow
    q = select(*_session_columns()).where(s.learner_id == learner_id, _is_conversation())
    if before is not None:
        q = q.where(tuple_(s.started_at, s.id) < tuple_(*before))
    return q.order_by(s.started_at.desc(), s.id.desc()).limit(limit + 1)


def _finding_columns() -> tuple:
    f = SessionFindingRow
    return (f.session_id, f.turn_seq, f.ord, f.kind, f.pattern_key, f.payload,
            f.confidence, f.rejected)


def page_findings_statement(learner_id: UUID, session_ids: list[UUID]):
    """The mistakes and words of a page of conversations, in one query."""
    f = SessionFindingRow
    return (select(*_finding_columns())
            .where(f.learner_id == learner_id, f.session_id.in_(session_ids),
                   f.kind.in_(("mistake", "word"))))


def saved_words_statement(learner_id: UUID, session_ids: list[UUID]):
    """Words saved while each conversation lasted. Not `first_session_id`: a
    word met before and saved in this conversation keeps its first one. A
    session that never ended (its server died) counts up to LOST_AFTER."""
    s, w = TutorSessionRow, LearnerWordRow
    until = func.coalesce(s.ended_at, s.started_at + LOST_AFTER) + SAVE_GRACE
    return (select(s.id, w.lemma, w.pos, w.article, w.gloss, w.saved_at)
            .join(w, and_(w.learner_id == s.learner_id,
                          w.saved_at >= s.started_at, w.saved_at <= until))
            .where(s.learner_id == learner_id, s.id.in_(session_ids))
            .order_by(w.saved_at, w.id))


def session_statement(learner_id: UUID, session_id: UUID):
    """One conversation, only if it is this learner's: someone else's is the
    same as one that doesn't exist."""
    s = TutorSessionRow
    return (select(*_session_columns(), s.clean_lines)
            .where(s.id == session_id, s.learner_id == learner_id, _is_conversation()))


def turns_statement(learner_id: UUID, session_id: UUID):
    """The lines of a conversation: none once they are forgotten
    (app/sessions/forget.py)."""
    t, s = SessionTurnRow, TutorSessionRow
    return (select(t.seq, t.speaker, t.text, t.start_ms, t.end_ms)
            .join(s, s.id == t.session_id)
            .where(t.session_id == session_id, s.learner_id == learner_id, t.text != "")
            .order_by(t.seq))


def session_findings_statement(learner_id: UUID, session_id: UUID):
    f = SessionFindingRow
    return (select(*_finding_columns())
            .where(f.session_id == session_id, f.learner_id == learner_id)
            .order_by(f.turn_seq, f.kind, f.ord))


def tutors_statement(learner_id: UUID, session_ids: list[UUID]):
    """Whose each of these sessions was: only the tutor's id (session_tutor)."""
    s = TutorSessionRow
    return (select(s.id, session_tutor())
            .where(s.learner_id == learner_id, s.id.in_(session_ids)))


def word_talks_statement(learner_id: UUID, session_ids: list[UUID]):
    """The conversations a page of words was first met in. (A word can be kept in a
    session that never became one: there is none to open then.)"""
    s = TutorSessionRow
    return (select(s.id, s.title_de, s.clean_lines)
            .where(s.learner_id == learner_id, s.id.in_(session_ids), _is_conversation()))


# ---- The database -----------------------------------------------------------------

async def _tutors(db: AsyncSession, learner_id: UUID, ids) -> dict[UUID, TutorId]:
    ids = [i for i in dict.fromkeys(ids) if i is not None]
    if not ids:
        return {}
    rows = (await db.execute(tutors_statement(learner_id, ids))).all()
    return {r.id: TutorId(r.tutor) for r in rows}


def _with_tutor(row, tutors: dict[UUID, TutorId], id: UUID | None):
    return replace(row, tutor=tutors.get(id, TutorId.NICO))


def _session(r) -> SessionRow:
    return SessionRow(
        id=r.id, started_at=r.started_at, ended_at=r.ended_at,
        billed_seconds=float(r.billed_seconds) if r.billed_seconds is not None else None,
        status=r.analysis_status, attempts=r.analysis_attempts or 0,
        analysis_at=r.analysis_at,
        recap_de=r.recap_de, recap_en=r.recap_en, title_de=r.title_de, title_en=r.title_en,
        last_turn_at=getattr(r, "last_turn_at", None), written=r.mode == "text",
    )


def _finding(r) -> FindingRow:
    return FindingRow(r.session_id, r.turn_seq, r.ord, r.kind, r.pattern_key,
                      dict(r.payload or {}), r.confidence, bool(r.rejected))


def _saved(r) -> SavedWordRow:
    return SavedWordRow(r.id, r.lemma, r.pos, r.article, r.gloss, r.saved_at)


# How many connections one overview may hold at once (the pool has 5 + 5).
OVERVIEW_AT_ONCE = 4


class SqlNotebookRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession],
                 reads: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._sessions = reads or read_only(sessions)

    async def overview(self, learner_id: UUID, now: datetime) -> Overview:
        async def latest_and_tutor(db):
            row = (await db.execute(latest_statement(learner_id))).first()
            return row, await _tutors(db, learner_id, [row.id] if row else [])

        totals, word_totals, (latest, tutors), latest_done, recent, mistakes = (
            await concurrently(
                self._sessions,
                lambda db: _one(db, totals_statement(learner_id)),
                lambda db: _one(db, word_totals_statement(learner_id)),
                latest_and_tutor,
                lambda db: _first(db, latest_statement(learner_id, done=True)),
                lambda db: _all(db, recent_statement(learner_id, now)),
                lambda db: _all(db, mistakes_statement(learner_id)),
                limit=OVERVIEW_AT_ONCE,
            )
        )
        count, seconds = totals
        words, saved = word_totals
        return Overview(
            conversations=count or 0, seconds=float(seconds or 0),
            words=words or 0, saved=saved or 0,
            latest=_with_tutor(_session(latest), tutors, latest.id) if latest else None,
            latest_done=_session(latest_done) if latest_done else None,
            recent=[_session(r) for r in recent],
            mistakes=[_mistake(r) for r in mistakes],
        )

    async def words(self, learner_id: UUID, *, saved_only: bool, limit: int,
                    before: tuple[datetime, int] | None) -> Words:
        async with self._sessions() as db:
            rows = (await db.execute(words_statement(
                learner_id, saved_only=saved_only, limit=limit, before=before))).all()
            latest = (await db.execute(latest_statement(learner_id, done=True))).first()
            ids = list({r.first_session_id for r in rows if r.first_session_id})
            tutors = await _tutors(db, learner_id, ids)
            talks = {}
            if ids:
                talks = {t.id: WordTalk(t.title_de, t.clean_lines) for t in (
                    await db.execute(word_talks_statement(learner_id, ids))).all()}
                for f in (await db.execute(page_findings_statement(learner_id, ids))).all():
                    if f.session_id in talks:
                        talks[f.session_id].findings.append(_finding(f))
        return Words(
            rows=[_with_tutor(
                      WordRow(r.id, r.lemma, r.pos, r.article, r.gloss, r.source,
                              r.saved_at, r.times_seen, r.first_seen_at, r.last_seen_at,
                              r.first_session_id, topic_id=r.topic_id),
                      tutors, r.first_session_id)
                  for r in rows],
            latest_id=latest.id if latest else None,
            talks=talks,
        )

    async def mistakes(self, learner_id: UUID) -> list[MistakeRow]:
        async with self._sessions() as db:
            rows = (await db.execute(mistakes_statement(learner_id))).all()
        return [_mistake(r) for r in rows]

    async def conversations(self, learner_id: UUID, *, limit: int,
                            before: tuple[datetime, UUID] | None) -> Conversations:
        async with self._sessions() as db:
            rows = [_session(r) for r in (await db.execute(conversations_statement(
                learner_id, limit=limit, before=before))).all()]
            ids = [r.id for r in rows[:limit]]
            findings, saved = [], []
            if ids:
                findings = [_finding(r) for r in (await db.execute(
                    page_findings_statement(learner_id, ids))).all()]
                saved = [_saved(r) for r in (await db.execute(
                    saved_words_statement(learner_id, ids))).all()]
            tutors = await _tutors(db, learner_id, ids)
        return Conversations(rows=[_with_tutor(r, tutors, r.id) for r in rows],
                             findings=findings, saved=saved)

    async def conversation(self, learner_id: UUID,
                           session_id: UUID) -> Conversation | None:
        async with self._sessions() as db:
            row = (await db.execute(session_statement(learner_id, session_id))).first()
            if row is None:
                return None
            turns = (await db.execute(turns_statement(learner_id, session_id))).all()
            findings = (await db.execute(
                session_findings_statement(learner_id, session_id))).all()
            saved = (await db.execute(
                saved_words_statement(learner_id, [session_id]))).all()
            tutors = await _tutors(db, learner_id, [session_id])
        return Conversation(
            session=_with_tutor(_session(row), tutors, session_id),
            turns=[TurnRow(t.seq, t.speaker, t.text, t.start_ms, t.end_ms) for t in turns],
            findings=[_finding(f) for f in findings],
            saved=[_saved(w) for w in saved],
            clean_lines=row.clean_lines,
        )


async def _one(db: AsyncSession, statement):
    return (await db.execute(statement)).one()


async def _first(db: AsyncSession, statement):
    return (await db.execute(statement)).first()


async def _all(db: AsyncSession, statement):
    return (await db.execute(statement)).all()


def _mistake(r) -> MistakeRow:
    return MistakeRow(
        key=r.pattern_key, status=r.status, occurrences=r.occurrences,
        sessions_seen=r.sessions_seen, correct_uses=r.correct_uses,
        clean_sessions=r.clean_sessions, last_seen_at=r.last_seen_at,
        updated_at=r.updated_at, examples=tuple(r.examples or ()),
        clean_uses=r.clean_uses, clean_days=r.clean_days, resolved_at=r.resolved_at,
        slipped_at=r.slipped_at, last_clean_at=r.last_clean_at,
        clean_after=r.clean_after, counted_at=r.counted_at,
    )


# ---- In memory, for tests -----------------------------------------------------------

@dataclass
class _Stored:
    learner_id: UUID
    row: SessionRow
    turns: list[TurnRow] = field(default_factory=list)
    findings: list[FindingRow] = field(default_factory=list)
    clean_lines: list[dict[str, Any]] | None = None


class InMemoryNotebook:
    """The same selection as the SQL above, over lists: what the routes are
    tested against. Seed it with add_session, add_finding, add_word and
    add_mistake."""

    def __init__(self) -> None:
        self.sessions: dict[UUID, _Stored] = {}
        self.words_of: dict[UUID, list[WordRow]] = {}
        self.mistakes_of: dict[UUID, list[MistakeRow]] = {}
        self._word_ids = 0

    # Seeding

    def add_session(self, learner_id: UUID, started_at: datetime, *,
                    ended_at: datetime | None = None, billed_seconds: float | None = None,
                    status: str | None = None, attempts: int = 0,
                    analysis_at: datetime | None = None, recap_de: str | None = None,
                    recap_en: str | None = None,
                    turns: tuple[tuple[str, str], ...] = (("tutor", "Hallo!"),
                                                          ("learner", "Hallo, Nico.")),
                    session_id: UUID | None = None,
                    last_turn_at: datetime | None = None,
                    tutor: TutorId = TutorId.NICO, written: bool = False,
                    title_de: str | None = None, title_en: str | None = None,
                    clean_lines: list[dict[str, Any]] | None = None) -> UUID:
        sid = session_id or uuid4()
        row = SessionRow(sid, started_at, ended_at, billed_seconds, status, attempts,
                         analysis_at, recap_de, recap_en, title_de, title_en,
                         last_turn_at or ended_at or started_at, tutor, written)
        self.sessions[sid] = _Stored(learner_id, row, [
            TurnRow(seq, speaker, text) for seq, (speaker, text) in enumerate(turns)],
            clean_lines=clean_lines)
        return sid

    def set_session(self, session_id: UUID, **changes) -> None:
        stored = self.sessions[session_id]
        stored.row = replace(stored.row, **changes)

    def forget(self, session_id: UUID) -> None:
        """What app/sessions/forget.py leaves of a conversation's lines."""
        stored = self.sessions[session_id]
        stored.turns = [replace(t, text="") for t in stored.turns]
        stored.clean_lines = None

    def add_finding(self, session_id: UUID, turn_seq: int, kind: str,
                    pattern_key: str | None = None, *, ord: int = 0,
                    confidence: float | None = None, rejected: bool = False,
                    **payload: Any) -> None:
        self.sessions[session_id].findings.append(FindingRow(
            session_id, turn_seq, ord, kind, pattern_key, payload, confidence, rejected))

    def add_word(self, learner_id: UUID, lemma: str, last_seen_at: datetime, *,
                 pos: str = "noun", article: str | None = None, gloss: str | None = None,
                 source: str = "taught", saved_at: datetime | None = None,
                 times_seen: int = 1, first_seen_at: datetime | None = None,
                 first_session_id: UUID | None = None,
                 topic_id: str | None = None) -> int:
        self._word_ids += 1
        self.words_of.setdefault(learner_id, []).append(WordRow(
            self._word_ids, lemma, pos, article, gloss, source, saved_at, times_seen,
            first_seen_at or last_seen_at, last_seen_at, first_session_id,
            topic_id=topic_id))
        return self._word_ids

    def add_mistake(self, learner_id: UUID, key: str, last_seen_at: datetime, *,
                    status: str = "active", occurrences: int = 1, sessions_seen: int = 1,
                    correct_uses: int = 0, clean_sessions: int = 0,
                    updated_at: datetime | None = None,
                    examples: tuple[dict[str, Any], ...] = (), clean_uses: int = 0,
                    clean_days: int = 0, resolved_at: datetime | None = None,
                    slipped_at: datetime | None = None,
                    last_clean_at: datetime | None = None,
                    clean_after: int | None = None,
                    counted_at: datetime | None = None) -> None:
        self.mistakes_of.setdefault(learner_id, []).append(MistakeRow(
            key, status, occurrences, sessions_seen, correct_uses, clean_sessions,
            last_seen_at, updated_at or last_seen_at, examples, clean_uses, clean_days,
            resolved_at, slipped_at, last_clean_at, clean_after, counted_at))

    # Reading, as the SQL does

    def _conversations(self, learner_id: UUID) -> list[_Stored]:
        mine = [s for s in self.sessions.values()
                if s.learner_id == learner_id
                and any(t.speaker == "learner" for t in s.turns)]
        return sorted(mine, key=lambda s: (s.row.started_at, str(s.row.id)), reverse=True)

    def _saved_during(self, learner_id: UUID, stored: _Stored) -> list[SavedWordRow]:
        r = stored.row
        until = (r.ended_at or r.started_at + LOST_AFTER) + SAVE_GRACE
        words = [w for w in self.words_of.get(learner_id, [])
                 if w.saved_at is not None and r.started_at <= w.saved_at <= until]
        return [SavedWordRow(r.id, w.lemma, w.pos, w.article, w.gloss, w.saved_at)
                for w in sorted(words, key=lambda w: (w.saved_at, w.id))]

    async def overview(self, learner_id: UUID, now: datetime) -> Overview:
        talks = self._conversations(learner_id)
        seconds = 0.0
        for s in talks:
            r = s.row
            seconds += lasted(r.started_at, r.ended_at, r.billed_seconds) or 0
        words = self.words_of.get(learner_id, [])
        done = [s for s in talks if s.row.status == "done"]
        return Overview(
            conversations=len(talks), seconds=seconds, words=len(words),
            saved=sum(w.saved_at is not None for w in words),
            latest=talks[0].row if talks else None,
            latest_done=done[0].row if done else None,
            recent=[s.row for s in talks
                    if (s.row.ended_at is not None
                        and s.row.ended_at >= now - REVIEWING_WINDOW)
                    or (s.row.ended_at is None
                        and s.row.started_at >= now - LOST_AFTER)],
            mistakes=list(self.mistakes_of.get(learner_id, [])),
        )

    async def words(self, learner_id: UUID, *, saved_only: bool, limit: int,
                    before: tuple[datetime, int] | None) -> Words:
        rows = [w for w in self.words_of.get(learner_id, [])
                if (not saved_only or w.saved_at is not None)
                and (before is None or (w.last_seen_at, w.id) < before)]
        rows = [_with_tutor(w, {i: s.row.tutor for i, s in self.sessions.items()},
                            w.first_session_id) for w in rows]
        rows.sort(key=lambda w: (w.last_seen_at, w.id), reverse=True)
        done = [s for s in self._conversations(learner_id) if s.row.status == "done"]
        return Words(rows=rows[:limit + 1], latest_id=done[0].row.id if done else None,
                     talks={s.row.id: WordTalk(s.row.title_de, s.clean_lines, [
                         f for f in s.findings if f.kind in ("mistake", "word")])
                            for s in self._conversations(learner_id)})

    async def mistakes(self, learner_id: UUID) -> list[MistakeRow]:
        return list(self.mistakes_of.get(learner_id, []))

    async def conversations(self, learner_id: UUID, *, limit: int,
                            before: tuple[datetime, UUID] | None) -> Conversations:
        talks = [s for s in self._conversations(learner_id)
                 if before is None or (s.row.started_at, str(s.row.id))
                 < (before[0], str(before[1]))][:limit + 1]
        page = talks[:limit]
        return Conversations(
            rows=[s.row for s in talks],
            findings=[f for s in page for f in s.findings if f.kind in ("mistake", "word")],
            saved=[w for s in page for w in self._saved_during(learner_id, s)],
        )

    async def conversation(self, learner_id: UUID,
                           session_id: UUID) -> Conversation | None:
        stored = self.sessions.get(session_id)
        if (stored is None or stored.learner_id != learner_id
                or not any(t.speaker == "learner" for t in stored.turns)):
            return None
        return Conversation(
            session=stored.row,
            turns=[t for t in stored.turns if t.text],
            findings=sorted(stored.findings, key=lambda f: (f.turn_seq, f.kind, f.ord)),
            saved=self._saved_during(learner_id, stored),
            clean_lines=stored.clean_lines,
        )


def get_notebook_repo() -> NotebookRepository:
    return SqlNotebookRepository(get_sessionmaker())
