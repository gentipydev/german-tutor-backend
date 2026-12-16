"""The topics as the app keeps them, with their version.

`TopicsContent` is GET /v1/content/topics: the topics in order, steps
included, without anything of the learner's (their results, kept words and
English help come with GET /v1/me/topics). Its `version` is a hash of exactly
what is served, so it changes when (and only when) the content does, the
same on every server instance; it is the route's ETag.

It comes in two sets. `topics` is what apps from before round 2 can show:
the trainings (A0–A2) alone. `topics.v2` (`?v=2`) is every format, the
preparations for a conversation (B1–C2) too. The manifest names both.

The content is read from the database (seeded from content.json) and kept
in this process for `ttl` seconds: a content migration reaches the app
within that time, through the manifest."""

import asyncio
import hashlib
import json
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.learners.schemas import CefrLevel
from app.topics.schemas import Format, Step, TopicContent

SET = "topics"  # the trainings: what apps before round 2 can show
SET_V2 = "topics.v2"  # every format

# What each set holds.
FORMATS_V1: frozenset[str] = frozenset({"training"})
FORMATS_V2: frozenset[str] = frozenset({"training", "prepare"})


class ContentTopic(BaseModel):
    """One topic as the app keeps it: GET /v1/topics/{id} without the
    learner's own fields (help, saved, progress), in the same order."""

    id: str
    level: CefrLevel
    format: Format
    title_de: str
    title_en: str
    blurb_de: str
    blurb_en: str
    drawing: str
    minutes: int
    step_count: int
    questions: int
    steps: list[Step]


class TopicsContent(BaseModel):
    version: str
    topics: list[ContentTopic]


def served(topics: Iterable[TopicContent],
           formats: frozenset[str] = FORMATS_V1) -> list[ContentTopic]:
    """The topics of these formats, as the app keeps them, in order."""
    return [ContentTopic(id=t.id, level=t.level, format=t.format, title_de=t.title_de,
                         title_en=t.title_en, blurb_de=t.blurb_de, blurb_en=t.blurb_en,
                         drawing=t.drawing, minutes=t.minutes, step_count=len(t.steps),
                         questions=t.questions, steps=t.steps)
            for t in topics if t.format in formats]


def version_of(topics: list[ContentTopic]) -> str:
    """16 hex digits of a sha256 over the canonical JSON of what is served."""
    canonical = json.dumps([t.model_dump(mode="json") for t in topics], sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def body_of(topics: Iterable[TopicContent],
            formats: frozenset[str] = FORMATS_V1) -> TopicsContent:
    content = served(topics, formats)
    return TopicsContent(version=version_of(content), topics=content)


@dataclass(frozen=True)
class TopicsSnapshot:
    topics: tuple[TopicContent, ...]
    body: TopicsContent  # the set `topics`: the trainings
    body_v2: TopicsContent | None = None  # the set `topics.v2`: every format
    by_id: dict[str, TopicContent] = field(default_factory=dict)

    @property
    def version(self) -> str:
        return self.body.version

    @property
    def everything(self) -> TopicsContent:
        return self.body_v2 or body_of(self.topics, FORMATS_V2)

    def versions(self) -> dict[str, str]:
        """Each set's version, as the manifest names them."""
        return {SET: self.version, SET_V2: self.everything.version}

    def words(self) -> list[tuple[str, str]]:
        """What every topic can keep in the notebook (its words and
        expressions) as `learner_words` knows them (lemma_key, pos)."""
        from app.topics.repository import word_key

        return list(dict.fromkeys(word_key(w) for t in self.topics for w in t.keepable))


class ContentCache:
    """The topics, read at most once per `ttl` seconds (one read at a time)."""

    def __init__(self, ttl: float = 300.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl = ttl
        self._clock = clock
        self._snapshot: TopicsSnapshot | None = None
        self._read_at = 0.0
        self._lock: asyncio.Lock | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    async def topics(self, load: Callable[[], Awaitable[list[TopicContent]]]) -> TopicsSnapshot:
        if self._fresh():
            return self._snapshot
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:
            self._lock, self._loop = asyncio.Lock(), loop
        async with self._lock:
            if self._fresh():
                return self._snapshot
            topics = tuple(await load())
            self._snapshot = TopicsSnapshot(topics, body_of(topics, FORMATS_V1),
                                            body_of(topics, FORMATS_V2),
                                            {t.id: t for t in topics})
            self._read_at = self._clock()
            return self._snapshot

    def _fresh(self) -> bool:
        return self._snapshot is not None and self._clock() - self._read_at < self.ttl

    def clear(self) -> None:
        self._snapshot = None


_cache = ContentCache()


def get_content_cache() -> ContentCache:
    return _cache
