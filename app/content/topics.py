"""The topics as the app keeps them, with their version.

`TopicsContent` is GET /v1/content/topics: the topics in order, steps
included, without anything of the learner's (their results, kept words and
English help come with GET /v1/me/topics). Its `version` is a hash of exactly
what is served, so it changes when (and only when) the content does, the
same on every server instance; it is the route's ETag.

It comes in three sets. `topics` is what apps from before round 2 can show:
the trainings (A0–A2) alone. `topics.v2` (`?v=2`) is every format, the
preparations for a conversation (B1–C2) too. Both hold the classic step
kinds alone, with their counts: an app from before the course drops a whole
topic over a kind it doesn't know. `topics.v3` (`?v=3`, the course,
2026-12-17) is everything: every kind (Hören, the listening exercises,
Grammatik) and each unit's `course`. The manifest names all three.

**What each app can draw** (the piece catalog, 2026-12-18): an app that
sends `X-Pieces` (`words@1,dialogue@1,gap@1,…`: the type versions its
registry draws) gets the set it asks for with only those pieces: a piece of
another version is converted when a converter exists
(app/pieces/convert.py), otherwise left out, and a topic missing a piece it
needs (one that isn't optional in it) is left out whole. Each step then also
carries its piece's `id`, `type`, `v` and `rev` (and `source`: its
attribution and licence, where the licence asks for them to be shown), each
topic its `rev`. An
app that sends no `X-Pieces` gets the three sets exactly as before, byte for
byte (tests/test_frozen_answers.py).

**A unit of the course after A2** (B1, 2027) is in none of them for an app that
doesn't say that it knows that course, and for nobody while its switch is off
(app/core/course.py).

The content is read from the database (what is live: app/pieces/live.py)
and kept in this process for `ttl` seconds; the pieces' periodic check
(app/pieces/service.py) clears it as soon as content changed."""

import asyncio
import hashlib
import json
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import BaseModel

from app.core.course import NO_MORE, More, goes_out
from app.learners.schemas import CefrLevel
from app.pieces.convert import convert
from app.pieces.live import LiveTopic, live_of
from app.topics.schemas import (
    CLASSIC_KINDS,
    Course,
    Format,
    Step,
    TopicContent,
    questions_in,
)

SET = "topics"  # the trainings: what apps before round 2 can show
SET_V2 = "topics.v2"  # every format
SET_V3 = "topics.v3"  # every format and every kind, with the course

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


class CourseTopic(ContentTopic):
    """A topic as the set `topics.v3` holds it: every step, and as a unit
    of the course its place and mission."""

    course: Course | None = None


class CourseContent(BaseModel):
    """The set `topics.v3`."""

    version: str
    topics: list[CourseTopic]


def is_for(topic: TopicContent, more: More = NO_MORE) -> bool:
    """Whether a topic goes out to an app that gets `more`: a unit of the course after A2
    only if it says it knows that course. The discussions go to everyone."""
    return topic.format != "training" or goes_out(topic.level, more)


def served(topics: Iterable[TopicContent],
           formats: frozenset[str] = FORMATS_V1) -> list[ContentTopic]:
    """The topics of these formats, as the app keeps them, in order: their
    steps of the classic kinds, and the counts of those."""
    return [ContentTopic(id=t.id, level=t.level, format=t.format, title_de=t.title_de,
                         title_en=t.title_en, blurb_de=t.blurb_de, blurb_en=t.blurb_en,
                         drawing=t.drawing, minutes=t.minutes,
                         step_count=len(t.classic_steps),
                         questions=t.classic_questions, steps=t.classic_steps)
            for t in topics if t.format in formats and is_for(t)]


def served_course(topics: Iterable[TopicContent]) -> list[CourseTopic]:
    """Every topic whole, in order: what the set `topics.v3` holds."""
    return [CourseTopic(id=t.id, level=t.level, format=t.format, title_de=t.title_de,
                        title_en=t.title_en, blurb_de=t.blurb_de, blurb_en=t.blurb_en,
                        drawing=t.drawing, minutes=t.minutes, step_count=len(t.steps),
                        questions=t.questions, steps=t.steps, course=t.course)
            for t in topics if is_for(t)]


def version_of(topics: list[ContentTopic]) -> str:
    """16 hex digits of a sha256 over the canonical JSON of what is served."""
    canonical = json.dumps([t.model_dump(mode="json") for t in topics], sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def body_of(topics: Iterable[TopicContent],
            formats: frozenset[str] = FORMATS_V1) -> TopicsContent:
    content = served(topics, formats)
    return TopicsContent(version=version_of(content), topics=content)


def course_body_of(topics: Iterable[TopicContent]) -> CourseContent:
    content = served_course(topics)
    return CourseContent(version=version_of(content), topics=content)


# ---- What an app can draw ---------------------------------------------------------------

HEADER = "X-Pieces"
_ENTRY = re.compile(r"^([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)?)@([1-9][0-9]{0,3})$")
Capability = frozenset[tuple[str, int]]


def capability(header: str | None) -> Capability | None:
    """What `X-Pieces` says the app draws: its `type@v` entries (anything
    else in it is passed over). None: no header, an app from before the
    piece catalog."""
    if header is None:
        return None
    found = (_ENTRY.match(part.strip()) for part in header[:4000].split(","))
    return frozenset((m[1], int(m[2])) for m in found if m is not None)


# What an app says beside the pieces it draws, in the same header: that it
# follows the grammar path (2026-12-21). It gets the path, the stricter meaning
# of "mastered" and how far each rule is; an app that doesn't say so gets what
# it always got. (A backend that doesn't know the entry passes over it.)
PATH = ("grammar_path", 1)


def follows_path(can: Capability | None) -> bool:
    return can is not None and PATH in can


def name_of(can: Capability) -> str:
    """A capability, spelled one way: sorted `type@v`."""
    return ",".join(f"{t}@{v}" for t, v in sorted(can))


def hash_of(value: Any) -> str:
    """16 hex digits of a sha256 over the canonical JSON."""
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def served_for(live: Iterable[LiveTopic], can: Capability, v: int = 3,
               more: More = NO_MORE) -> dict:
    """The set an app asks for (`v`: 1 the trainings, 2 every format, both
    in the classic kinds; 3 everything, with `course`), as an app that draws
    `can` gets it: `{"version", "topics"}`, each step with its piece's `id`,
    `type`, `v` and `rev`, each topic with its `rev`. `more`: the levels after
    A2 whose course it gets (app/core/course.py)."""
    formats = FORMATS_V1 if v <= 1 else FORMATS_V2
    by_type: dict[str, set[int]] = {}
    for type_, version in can:
        by_type.setdefault(type_, set()).add(version)
    topics = []
    for item in live:
        topic = item.topic
        if topic.format not in formats or not is_for(topic, more):
            continue
        steps, questions, whole = [], 0, True
        for step, ref in zip(topic.steps, item.refs, strict=True):
            drawn = None
            if v >= 3 or step.kind in CLASSIC_KINDS:
                data = step.model_dump(mode="json")
                drawn = convert(ref.type, ref.v, data, by_type.get(ref.type, set()))
            if drawn is None:
                if ref.optional:
                    continue
                whole = False
                break
            as_v, data = drawn
            steps.append({**data, "kind": step.kind, "id": ref.id, "type": ref.type,
                          "v": as_v, "rev": ref.rev}
                         | ({"source": dict(ref.source)} if ref.source else {}))
            questions += questions_in(step)
        if not whole or not steps:
            continue
        out = {"id": topic.id, "rev": item.rev, "level": topic.level.value,
               "format": topic.format, "title_de": topic.title_de,
               "title_en": topic.title_en, "blurb_de": topic.blurb_de,
               "blurb_en": topic.blurb_en, "drawing": topic.drawing,
               "minutes": topic.minutes, "step_count": len(steps), "questions": questions,
               "steps": steps}
        if v >= 3:
            out["course"] = (topic.course.model_dump(mode="json")
                             if topic.course is not None else None)
        topics.append(out)
    return {"version": hash_of(topics), "topics": topics}


@dataclass(frozen=True)
class TopicsSnapshot:
    topics: tuple[TopicContent, ...]
    body: TopicsContent  # the set `topics`: the trainings
    body_v2: TopicsContent | None = None  # the set `topics.v2`: every format
    by_id: dict[str, TopicContent] = field(default_factory=dict)
    body_v3: CourseContent | None = None  # the set `topics.v3`: the course
    # The same topics, each step knowing its piece.
    live: tuple[LiveTopic, ...] = ()
    # The sets as apps of different capabilities get them, the last few asked for.
    _for_apps: OrderedDict = field(default_factory=OrderedDict, compare=False, repr=False)

    # Capabilities kept at once: one per app version in use.
    KEPT: ClassVar[int] = 24

    def for_app(self, can: Capability, v: int = 3, more: More = NO_MORE) -> dict:
        """The set `v` for an app that draws `can` (kept per capability)."""
        key = (name_of(can), min(max(v, 1), 3), more)
        found = self._for_apps.get(key)
        if found is None:
            live = self.live or tuple(live_of(t) for t in self.topics)
            found = self._for_apps[key] = served_for(live, can, key[1], more)
            while len(self._for_apps) > self.KEPT:
                self._for_apps.popitem(last=False)
        else:
            self._for_apps.move_to_end(key)
        return found

    def versions_for(self, can: Capability, more: More = NO_MORE) -> dict[str, str]:
        """Each set's version for an app that draws `can`."""
        return {name: self.for_app(can, v, more)["version"]
                for v, name in enumerate((SET, SET_V2, SET_V3), start=1)}

    @property
    def version(self) -> str:
        return self.body.version

    @property
    def everything(self) -> TopicsContent:
        return self.body_v2 or body_of(self.topics, FORMATS_V2)

    @property
    def course(self) -> CourseContent:
        return self.body_v3 or course_body_of(self.topics)

    def versions(self) -> dict[str, str]:
        """Each set's version, as the manifest names them."""
        return {SET: self.version, SET_V2: self.everything.version,
                SET_V3: self.course.version}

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

    async def topics(self, load: Callable[[], Awaitable[list]]) -> TopicsSnapshot:
        """The snapshot; `load` gives the topics in order, as `LiveTopic`s
        (from the database) or plain `TopicContent`s."""
        if self._fresh():
            return self._snapshot
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:
            self._lock, self._loop = asyncio.Lock(), loop
        async with self._lock:
            if self._fresh():
                return self._snapshot
            live = tuple(live_of(t) for t in await load())
            topics = tuple(t.topic for t in live)
            self._snapshot = TopicsSnapshot(topics, body_of(topics, FORMATS_V1),
                                            body_of(topics, FORMATS_V2),
                                            {t.id: t for t in topics},
                                            course_body_of(topics), live)
            self._read_at = self._clock()
            return self._snapshot

    def _fresh(self) -> bool:
        return self._snapshot is not None and self._clock() - self._read_at < self.ttl

    def clear(self) -> None:
        self._snapshot = None


_cache = ContentCache()


def get_content_cache() -> ContentCache:
    return _cache
