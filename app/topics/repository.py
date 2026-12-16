"""Reading the topics and writing a learner's results. Each call is one short
session, like app/notebook/repository.py. Every statement about a learner
names them (tests/test_topics_sql.py compiles each one and checks), so a
learner only ever reads and writes their own results and kept words.

The topics themselves are content: the same for everyone, validated as they
are read (app/topics/schemas.py). One that doesn't validate is left out and
logged, so a bad row never breaks the page."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.brain.models import LearnerWordRow
from app.brain.repository import InMemoryMemories
from app.core.db import concurrently, get_sessionmaker, read_only
from app.core.idempotency import Idem, InMemoryKeys, claim, remember
from app.topics import content
from app.topics.models import TopicProgressRow, TopicRow, TopicStepRow
from app.topics.rules import Folded, fold
from app.topics.schemas import Progress, TopicContent, Word, format_of

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Found:
    """One topic as a learner sees it: its content, their results (None until
    they finish it once), and which of its words they have kept."""

    topic: TopicContent
    progress: Progress | None
    saved: frozenset[str]  # the kept words' and expressions' `de`


class TopicRepository(Protocol):
    async def topics(self, learner_id: UUID) -> list[tuple[TopicContent, Progress | None]]:
        """Every topic in order, with the learner's results."""

    async def topic(self, learner_id: UUID, topic_id: str) -> Found | None:
        """One topic, or None if there is no such topic."""

    async def finish(self, learner_id: UUID, topic_id: str, correct: int,
                     total: int, *, idem: Idem | None = None) -> Folded:
        """The learner finished the topic with `correct` of `total` (checked
        by the route): their results, folded in one transaction. With `idem`,
        done once: the same key answers with the same fold."""

    async def content(self) -> list[TopicContent]:
        """Every topic in order, steps included: the same for everyone (the
        content cache's source, app/content/topics.py)."""

    async def mine(self, learner_id: UUID,
                   words: list[tuple[str, str]]) -> tuple[dict[str, Progress],
                                                          set[tuple[str, str]]]:
        """The learner's results by topic, and which of `words` (word_key
        pairs) they have kept."""


# ---- Statements (tests/test_topics_sql.py) ---------------------------------------------

def topics_statement():
    return select(TopicRow).order_by(TopicRow.position)


def steps_statement(topic_ids: list[str] | None = None):
    stmt = select(TopicStepRow).order_by(TopicStepRow.topic_id, TopicStepRow.position)
    if topic_ids is not None:
        stmt = stmt.where(TopicStepRow.topic_id.in_(topic_ids))
    return stmt


def progress_statement(learner_id: UUID, topic_id: str | None = None):
    stmt = select(TopicProgressRow).where(TopicProgressRow.learner_id == learner_id)
    if topic_id is not None:
        stmt = stmt.where(TopicProgressRow.topic_id == topic_id)
    return stmt


def progress_lock_statement(learner_id: UUID, topic_id: str):
    return progress_statement(learner_id, topic_id).with_for_update()


def _values(p: Progress) -> dict:
    return p.model_dump()


def insert_progress_statement(learner_id: UUID, topic_id: str, p: Progress):
    return (
        pg_insert(TopicProgressRow)
        .values(learner_id=learner_id, topic_id=topic_id, **_values(p))
        .on_conflict_do_nothing(
            index_elements=[TopicProgressRow.learner_id, TopicProgressRow.topic_id]
        )
        .returning(TopicProgressRow.topic_id)
    )


def update_progress_statement(learner_id: UUID, topic_id: str, p: Progress):
    return (
        update(TopicProgressRow)
        .where(TopicProgressRow.learner_id == learner_id,
               TopicProgressRow.topic_id == topic_id)
        .values(**_values(p))
    )


def saved_words_statement(learner_id: UUID, keys: list[tuple[str, str]]):
    """Which of these words (lemma_key, pos) the learner has kept."""
    return (
        select(LearnerWordRow.lemma_key, LearnerWordRow.pos)
        .where(LearnerWordRow.learner_id == learner_id,
               LearnerWordRow.saved_at.is_not(None),
               tuple_(LearnerWordRow.lemma_key, LearnerWordRow.pos).in_(keys))
    )


def word_key(word: Word) -> tuple[str, str]:
    """How `learner_words` knows a word (its unique key, with the learner)."""
    return word.de.lower(), word.pos


def progress_of(row: TopicProgressRow) -> Progress:
    return Progress(
        best_correct=row.best_correct, best_total=row.best_total,
        last_correct=row.last_correct, last_total=row.last_total,
        times_done=row.times_done, first_done_at=row.first_done_at,
        last_done_at=row.last_done_at,
    )


def topic_of(row: TopicRow, steps: Iterable[TopicStepRow]) -> TopicContent | None:
    """A topic from its rows; its format is its steps' (no column for it, so
    this reads the tables before and after round 2's content alike)."""
    steps = list(steps)
    try:
        return TopicContent.model_validate({
            "id": row.id, "level": row.level, "title_de": row.title_de,
            "title_en": row.title_en, "blurb_de": row.blurb_de, "blurb_en": row.blurb_en,
            "drawing": row.drawing, "minutes": row.minutes,
            "format": format_of([s.kind for s in steps]),
            "steps": [{**s.content, "kind": s.kind} for s in steps],
        })
    except ValidationError:
        log.exception("topic %r doesn't validate; left out", row.id)
        return None


# ---- Postgres --------------------------------------------------------------------------

class SqlTopicRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession],
                 reads: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._sessions = sessions
        self._reads = reads or read_only(sessions)

    async def topics(self, learner_id: UUID) -> list[tuple[TopicContent, Progress | None]]:
        async with self._reads() as db:
            rows = (await db.scalars(topics_statement())).all()
            steps = (await db.scalars(steps_statement())).all()
            mine = (await db.scalars(progress_statement(learner_id))).all()
        by_topic: dict[str, list[TopicStepRow]] = {}
        for s in steps:
            by_topic.setdefault(s.topic_id, []).append(s)
        progress = {p.topic_id: progress_of(p) for p in mine}
        out = []
        for row in rows:
            topic = topic_of(row, by_topic.get(row.id, []))
            if topic is not None:
                out.append((topic, progress.get(row.id)))
        return out

    async def topic(self, learner_id: UUID, topic_id: str) -> Found | None:
        async with self._reads() as db:
            row = await db.get(TopicRow, topic_id)
            if row is None:
                return None
            steps = (await db.scalars(steps_statement([topic_id]))).all()
            topic = topic_of(row, steps)
            if topic is None:
                return None
            mine = await db.scalar(progress_statement(learner_id, topic_id))
            keys = [word_key(w) for w in topic.keepable]
            kept = set((await db.execute(saved_words_statement(learner_id, keys))).all())
        saved = frozenset(w.de for w in topic.keepable if word_key(w) in kept)
        return Found(topic, progress_of(mine) if mine else None, saved)

    async def finish(self, learner_id: UUID, topic_id: str, correct: int,
                     total: int, *, idem: Idem | None = None) -> Folded:
        now = datetime.now(UTC)
        async with self._sessions() as db, db.begin():
            if (stored := await claim(db, idem)) is not None:
                return folded_of(stored)
            row = await db.scalar(progress_lock_statement(learner_id, topic_id))
            if row is None:
                folded = fold(None, correct, total, now)
                inserted = (await db.execute(
                    insert_progress_statement(learner_id, topic_id, folded.progress)
                )).first()
                if inserted is not None:
                    await remember(db, idem, stored_of(folded))
                    return folded
                # Finished twice at once: the other one is in; fold onto it.
                row = await db.scalar(progress_lock_statement(learner_id, topic_id))
            folded = fold(progress_of(row), correct, total, now)
            await db.execute(update_progress_statement(learner_id, topic_id, folded.progress))
            await remember(db, idem, stored_of(folded))
        return folded

    async def content(self) -> list[TopicContent]:
        rows, steps = await concurrently(
            self._reads,
            lambda db: _all(db, topics_statement()),
            lambda db: _all(db, steps_statement()),
        )
        by_topic: dict[str, list[TopicStepRow]] = {}
        for s in steps:
            by_topic.setdefault(s.topic_id, []).append(s)
        return [t for row in rows
                if (t := topic_of(row, by_topic.get(row.id, []))) is not None]

    async def mine(self, learner_id: UUID,
                   words: list[tuple[str, str]]) -> tuple[dict[str, Progress],
                                                          set[tuple[str, str]]]:
        reads = [lambda db: _all(db, progress_statement(learner_id))]
        if words:
            reads.append(lambda db: _rows(db, saved_words_statement(learner_id, words)))
        found = await concurrently(self._reads, *reads)
        progress = {p.topic_id: progress_of(p) for p in found[0]}
        kept = {tuple(r) for r in found[1]} if words else set()
        return progress, kept


async def _all(db: AsyncSession, statement) -> list:
    return list((await db.scalars(statement)).all())


async def _rows(db: AsyncSession, statement) -> list:
    return list((await db.execute(statement)).all())


def stored_of(folded: Folded) -> dict:
    """What an idempotency key keeps of a finish."""
    return {"progress": folded.progress.model_dump(mode="json"),
            "improved": folded.improved, "first": folded.first}


def folded_of(stored: dict) -> Folded:
    return Folded(Progress.model_validate(stored["progress"]), improved=stored["improved"],
                  first=stored["first"])


# ---- In memory (tests) -------------------------------------------------------------------

class InMemoryTopics:
    """The same over content.json and dicts: what the routes are tested
    against. Kept words are read from the tests' memory store, where the
    "Merken" route saves them."""

    def __init__(self, memories: InMemoryMemories | None = None,
                 topics: Iterable[TopicContent] | None = None,
                 keys: InMemoryKeys | None = None) -> None:
        self.authored = list(topics if topics is not None else content.topics())
        self.memories = memories
        self.progress: dict[tuple[UUID, str], Progress] = {}
        self.fail: Exception | None = None
        self.keys = keys or InMemoryKeys()
        self.content_reads = 0

    def _check(self) -> None:
        if self.fail:
            raise self.fail

    async def topics(self, learner_id: UUID) -> list[tuple[TopicContent, Progress | None]]:
        self._check()
        return [(t, self.progress.get((learner_id, t.id))) for t in self.authored]

    async def topic(self, learner_id: UUID, topic_id: str) -> Found | None:
        self._check()
        topic = next((t for t in self.authored if t.id == topic_id), None)
        if topic is None:
            return None
        kept: set[tuple[str, str]] = set()
        if self.memories is not None:
            for key, word in self.memories.words.get(learner_id, {}).items():
                if word.saved_at is not None:
                    kept.add(key)
        saved = frozenset(w.de for w in topic.keepable if word_key(w) in kept)
        return Found(topic, self.progress.get((learner_id, topic_id)), saved)

    async def finish(self, learner_id: UUID, topic_id: str, correct: int,
                     total: int, *, idem: Idem | None = None) -> Folded:
        self._check()
        if (stored := self.keys.claim(idem)) is not None:
            return folded_of(stored)
        folded = fold(self.progress.get((learner_id, topic_id)), correct, total,
                      datetime.now(UTC))
        self.progress[(learner_id, topic_id)] = folded.progress
        self.keys.remember(idem, stored_of(folded))
        return folded

    async def content(self) -> list[TopicContent]:
        self._check()
        self.content_reads += 1
        return list(self.authored)

    async def mine(self, learner_id: UUID,
                   words: list[tuple[str, str]]) -> tuple[dict[str, Progress],
                                                          set[tuple[str, str]]]:
        self._check()
        progress = {topic: p for (who, topic), p in self.progress.items() if who == learner_id}
        kept: set[tuple[str, str]] = set()
        if self.memories is not None:
            for key, word in self.memories.words.get(learner_id, {}).items():
                if word.saved_at is not None and key in words:
                    kept.add(key)
        return progress, kept


def get_topic_repo() -> TopicRepository:
    return SqlTopicRepository(get_sessionmaker())
