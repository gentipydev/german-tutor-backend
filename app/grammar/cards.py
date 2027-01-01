"""The grammar cards: a versioned content set, the same for everyone.

A card per pattern of the brain's catalog (app/brain/catalog.py) that
counts from A1 or A2: its German name (the catalog's `label_de`), the rule
in one or two sentences (German, and English for the help levels), two
examples with the motion that shows the rule, and three or four exercises in
the topics' own kinds (gap, build, choice; the right answer first).

Since the piece catalog (2026-12-18) a card is built as a topic is: a row of
its own fields (`grammar_cards`: the pattern key, the two rules) and its
pieces in order (`grammar_card_pieces`: two `grammar.example`, then its
exercises), read from what is live and checked before it is served. The
repo's 26 cards are authored in content/grammar/ and seeded
(`scripts/pieces.py seed`); a card's level and name stay the catalog's. No
learner row refers to a card except by its pattern key, which is the card's
primary key and never changes.

Served at `GET /v1/content/grammar` with its version (a hash of what is
served, also the ETag); the manifest names it as `grammar`. An app that
sends `X-Pieces` gets the cards it can draw whole, each with its `rev` and
each example and exercise with its piece's `id`, `type`, `v` and `rev`; an
app that sends none gets the set exactly as before, byte for byte.

**Rules to play with** (2026-12-21) are a second set, `grammar.v2` (`?v=2`,
for apps that send `X-Pieces`): the same cards, each with its scene (a
`grammar.scene`, where it has one), what the rule does in the sentence of
each exercise (`show`), and its **practice**: every live piece with the
card's `pattern_key` and the tag `practice` (the view
`grammar_practice_live`), each with its level. So an exercise published, by
the content pipeline or in the dashboard, is under its rule as soon as it is
checked, and nothing has to be put in order. The set `grammar` never shows
any of it: apps from before keep what they have.

**Rules learnt after A2** (B1, 2027), and practice at those levels, go only to an
app that knows that course, while its switch is on (app/core/course.py)."""

import asyncio
import hashlib
import json
import logging
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from typing import Annotated, Any, ClassVar, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.brain.catalog import CATALOG
from app.core.course import NO_MORE, More, goes_out
from app.core.db import concurrently, get_sessionmaker, read_only
from app.learners.schemas import CefrLevel
from app.pieces.convert import convert
from app.pieces.live import MODELLED, PieceRef, shown_source
from app.topics.schemas import BuildStep, ChoiceStep, GapStep

log = logging.getLogger(__name__)

SET = "grammar"
SET_V2 = "grammar.v2"  # with scenes, `show` and practice

# What may be practised under a card (catalog/grammar_card/v1/meta.json says
# the same, `pieces.practice`), and the order of the levels.
PRACTICE_TYPES = frozenset({"gap", "build", "choice", "article", "grammar.sort",
                            "grammar.endings", "grammar.change", "grammar.place"})
LEVELS = ("A0", "A1", "A2", "B1")

Motion = Literal["move", "light", "article"]
_PUNCT = re.compile(r"^[„“\"'(]+|[.,!?;:…“\"')]+$")
_LIT = re.compile(r"\[([^\[\]]+)\]")
_Text = Annotated[str, Field(min_length=1, max_length=240)]
Capability = frozenset[tuple[str, int]]


def words_of(sentence: str) -> list[str]:
    """The sentence's words as the app lays them out: split on spaces,
    without the punctuation around each."""
    return [_PUNCT.sub("", w) for w in sentence.split()]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class Example(_Strict):
    """A sentence that shows the rule, and how: `move` (the word in `focus`
    travels into its place from above the word at `from`), `light` (the
    words in `focus` light up; a part in [brackets] lights alone), `article`
    (each `word=der|die|das` in `focus` takes that article's colour). As a
    piece: the type `grammar.example`."""

    de: _Text
    en: _Text
    motion: Motion
    focus: Annotated[list[Annotated[str, Field(min_length=1, max_length=40)]],
                     Field(min_length=1, max_length=8)]
    start: int | None = Field(default=None, alias="from")

    @model_validator(mode="after")
    def _focus_in_sentence(self) -> "Example":
        words = words_of(self.de)
        if self.motion == "move":
            if len(self.focus) != 1 or self.focus[0] not in words:
                raise ValueError("a move is one word of the sentence")
            if self.start is None or not 0 <= self.start < len(words) \
                    or self.start == words.index(self.focus[0]):
                raise ValueError("a move starts at another word of the sentence")
            return self
        if self.start is not None:
            raise ValueError("only a move has `from`")
        for item in self.focus:
            if self.motion == "article":
                word, _, article = item.partition("=")
                if article not in ("der", "die", "das") or word not in words:
                    raise ValueError(f"not word=article of the sentence: {item}")
            else:
                if item.count("[") != item.count("]"):
                    raise ValueError(f"unbalanced brackets: {item}")
                if _LIT.sub(r"\1", item) not in words:
                    raise ValueError(f"not a word of the sentence: {item}")
        return self


Exercise = Annotated[GapStep | BuildStep | ChoiceStep, Field(discriminator="kind")]
_EXERCISE = TypeAdapter(Exercise)


class GrammarCard(_Strict):
    key: str
    level: CefrLevel
    title_de: _Text
    rule_de: _Text
    rule_en: _Text
    examples: Annotated[list[Example], Field(min_length=2, max_length=2)]
    exercises: Annotated[list[Exercise], Field(min_length=3, max_length=4)]


class GrammarFile(_Strict):
    """Cards as one document, without what the catalog says (their level
    and name come from it): how they were written before they were pieces,
    and still a handy shape to validate a card whole."""

    class Card(_Strict):
        key: str
        rule_de: _Text
        rule_en: _Text
        examples: list[Example]
        exercises: list[Exercise]

    cards: list[Card]


class GrammarContent(BaseModel):
    """The set `grammar`: GET /v1/content/grammar."""

    version: str
    cards: list[GrammarCard]


def cards_of(raw: GrammarFile) -> list[GrammarCard]:
    """Each card with its level and name from the catalog; a key the
    catalog doesn't have, or one that never counts, is an error."""
    out = []
    for c in raw.cards:
        pattern = CATALOG.get(c.key)
        if pattern is None or pattern.min_level is None:
            raise ValueError(f"not a pattern of the catalog: {c.key}")
        out.append(GrammarCard(key=c.key, level=pattern.min_level,
                               title_de=pattern.label_de, rule_de=c.rule_de,
                               rule_en=c.rule_en, examples=c.examples,
                               exercises=c.exercises))
    return out


def version_of(cards: list[GrammarCard]) -> str:
    """16 hex digits of a sha256 over the canonical JSON of what is served."""
    canonical = json.dumps([c.model_dump(mode="json", by_alias=True) for c in cards],
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


# ---- Cards as served: built from their pieces -------------------------------------------

@dataclass(frozen=True)
class Part:
    """A piece served as the data its checks let through (it has no model): a
    card's scene, or an exercise to practise, with its level."""

    ref: PieceRef
    data: Mapping[str, Any]
    level: str | None = None

    def served(self) -> dict:
        """As the set `grammar.v2` holds it."""
        return {**self.data, "id": self.ref.id, "type": self.ref.type, "v": self.ref.v,
                "rev": self.ref.rev} | ({"level": self.level} if self.level else {}) | (
                    {"source": dict(self.ref.source)} if self.ref.source else {})


@dataclass(frozen=True)
class LiveCard:
    """A card as served: validated, with its `rev` and, in order, the piece
    each example and each exercise came from; its scene, and what there is
    to practise under it, easiest level first."""

    card: GrammarCard
    rev: int
    examples: tuple[PieceRef, ...]
    exercises: tuple[PieceRef, ...]
    scene: Part | None = None
    practice: tuple[Part, ...] = ()


def part_of(piece: Mapping[str, Any]) -> Part:
    return Part(PieceRef(piece["id"], piece["type"], piece["v"], piece["rev"], False,
                         shown_source(piece.get("licence"), piece.get("attribution"))),
                piece["data"], piece.get("level"))


def build_card(fields: Mapping[str, Any], pieces: Sequence[Mapping[str, Any]],
               practice: Iterable[Mapping[str, Any]] = ()) -> LiveCard | None:
    """A card from its row (`grammar_cards_live`), its live pieces in order
    (each: id, type, v, rev, data, role) and the live exercises to practise
    under it (each also with its level). None: it can't be served (a
    pattern the catalog doesn't have, a piece no model holds, a card that
    doesn't validate whole): left out and logged, the last line of defence
    after the checks that let it go live."""
    key = fields["pattern_key"]
    pattern = CATALOG.get(key)
    if pattern is None or pattern.min_level is None:
        log.error("grammar card %r: not a pattern of the catalog; left out", key)
        return None
    examples, exercises, refs = [], [], {"example": [], "exercise": []}
    scene = None
    for piece in pieces:
        if piece["role"] == "scene":
            scene = part_of(piece)
            continue
        held = convert(piece["type"], piece["v"], piece["data"], MODELLED)
        if held is None:
            log.error("grammar card %r: no model for its piece %s (%s@%s); left out", key,
                      piece["id"], piece["type"], piece["v"])
            return None
        v, data = held
        ref = PieceRef(piece["id"], piece["type"], v, piece["rev"], False,
                       shown_source(piece.get("licence"), piece.get("attribution")))
        if piece["role"] == "example":
            examples.append(data)
        else:
            exercises.append({**data, "kind": piece["type"]})
        refs[piece["role"]].append(ref)
    try:
        card = GrammarCard(key=key, level=pattern.min_level, title_de=pattern.label_de,
                           rule_de=fields["rule_de"], rule_en=fields["rule_en"],
                           examples=[Example.model_validate(e) for e in examples],
                           exercises=[_EXERCISE.validate_python(e) for e in exercises])
    except ValidationError:
        log.exception("grammar card %r doesn't validate; left out", key)
        return None
    offered = sorted((part_of(p) for p in practice
                      if p["type"] in PRACTICE_TYPES and p.get("level") in LEVELS),
                     key=lambda p: (LEVELS.index(p.level), p.ref.id))
    return LiveCard(card, fields.get("rev", 1), tuple(refs["example"]),
                    tuple(refs["exercise"]), scene, tuple(offered))


def build_cards(cards: Iterable[Mapping[str, Any]], pieces: Iterable[Mapping[str, Any]],
                practice: Iterable[Mapping[str, Any]] = ()) -> list[LiveCard]:
    """Every live card, in the order given; `pieces` and `practice` carry the
    pattern of their card as `card`, `pieces` in order within each."""
    def by_card(rows: Iterable[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
        out: dict[str, list[Mapping[str, Any]]] = {}
        for row in rows:
            out.setdefault(row["card"], []).append(row)
        return out

    parts, offered = by_card(pieces), by_card(practice)
    return [c for row in cards
            if (c := build_card(row, parts.get(row["pattern_key"], []),
                                offered.get(row["pattern_key"], ()))) is not None]


@cache
def repo_live_cards() -> tuple[LiveCard, ...]:
    """The repo's cards (content/grammar/), as served."""
    from app.pieces.content import repo_cards

    out = []
    for card in repo_cards():
        built = build_card(card.fields | {"rev": 1}, [
            {"id": p.id, "type": p.type, "v": p.v, "rev": 1, "data": p.data, "role": p.role}
            for p in card.pieces])
        if built is None:
            raise ValueError(f"content/grammar/{card.pattern_key}.json can't be served")
        out.append(built)
    return tuple(out)


@cache
def grammar() -> GrammarContent:
    """The repo's cards as an app without `X-Pieces` gets them (what the
    tests' in-memory repository serves)."""
    return content_of([c.card for c in repo_live_cards()])


def content_of(cards: list[GrammarCard]) -> GrammarContent:
    """The set `grammar`: the rules of A0 to A2, without what its exercises show
    (`grammar.v2`)."""
    cards = [c.model_copy(update={"exercises": [
        e.model_copy(update={"show": None}) if e.show is not None else e
        for e in c.exercises]}) for c in cards if goes_out(c.level, NO_MORE)]
    return GrammarContent(version=version_of(cards), cards=cards)


def served_for(live: Iterable[LiveCard], can: Capability, v: int = 1,
               more: More = NO_MORE) -> dict:
    """The set as an app that draws `can` gets it: `{"version", "cards"}`,
    only the cards it can draw whole (a card needs its examples and its
    exercises), each with its `rev`, each example and exercise with its
    piece's `id`, `type`, `v` and `rev`. `v` 2: the set `grammar.v2`, with
    `scene`, `show` and `practice`, as far as the app draws them. `more`: the
    levels after A2 whose course it gets."""
    by_type: dict[str, set[int]] = {}
    for type_, version in can:
        by_type.setdefault(type_, set()).add(version)

    def drawn(items, refs, *, kind: bool) -> list[dict] | None:
        out = []
        for item, ref in zip(items, refs, strict=True):
            data = item.model_dump(mode="json", by_alias=True)
            if v < 2:
                data.pop("show", None)
            given = convert(ref.type, ref.v, data, by_type.get(ref.type, set()))
            if given is None:
                return None
            as_v, data = given
            out.append({**data, **({"kind": ref.type} if kind else {}), "id": ref.id,
                        "type": ref.type, "v": as_v, "rev": ref.rev}
                       | ({"source": dict(ref.source)} if ref.source else {}))
        return out

    def can_draw(part: Part) -> bool:
        return part.ref.v in by_type.get(part.ref.type, set())

    cards = []
    for item in live:
        if not goes_out(item.card.level, more):
            continue
        examples = drawn(item.card.examples, item.examples, kind=False)
        exercises = drawn(item.card.exercises, item.exercises, kind=True)
        if examples is None or exercises is None:
            continue
        card = item.card
        out = {"key": card.key, "rev": item.rev, "level": card.level.value,
               "title_de": card.title_de, "rule_de": card.rule_de,
               "rule_en": card.rule_en, "examples": examples, "exercises": exercises}
        if v >= 2:
            if item.scene is not None and can_draw(item.scene):
                out["scene"] = item.scene.served()
            out["practice"] = [p.served() for p in item.practice
                               if can_draw(p) and goes_out(p.level, more)]
        cards.append(out)
    canonical = json.dumps(cards, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"version": hashlib.sha256(canonical.encode()).hexdigest()[:16], "cards": cards}


# ---- Where they are read from -----------------------------------------------------------

class GrammarRepository(Protocol):
    async def cards(self) -> list[LiveCard]:
        """Every card that may be served, in order."""


def live_cards_statement():
    """The cards that may be served, in order (the view
    `grammar_cards_live`: published, checked as they are, every piece live)."""
    return text("select pattern_key, rule_de, rule_en, rev from public.grammar_cards_live "
                "order by position")


def live_card_pieces_statement():
    """Their live pieces, in order within each card."""
    return text(
        "select g.pattern_key as card, g.role, p.id, p.type, p.v, p.rev, p.data, p.licence, "
        "p.attribution from public.grammar_card_pieces g "
        "join public.pieces_live p on p.id = g.piece_id "
        "join public.grammar_cards_live c on c.pattern_key = g.pattern_key "
        "order by g.pattern_key, g.position")


def practice_there_statement():
    """Whether the database has the view of what there is to practise: a
    backend is deployed the moment it is pushed, its migrations go in by hand,
    and until then the cards are served without practice."""
    return text("select to_regclass('public.grammar_practice_live') is not null")


def live_practice_statement():
    """The live exercises to practise, with the pattern they are for (the
    view `grammar_practice_live`: free, tagged `practice`)."""
    return text(
        "select pattern_key as card, level::text as level, id, type, v, rev, data, licence, "
        "attribution from public.grammar_practice_live order by pattern_key, id")


class SqlGrammarRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._reads = read_only(sessions)

    async def cards(self) -> list[LiveCard]:
        async def rows(db: AsyncSession, statement) -> list:
            return list((await db.execute(statement)).mappings().all())

        async def practised(db: AsyncSession) -> list:
            if not await db.scalar(practice_there_statement()):
                log.warning("no view grammar_practice_live yet: the cards go without practice")
                return []
            return await rows(db, live_practice_statement())

        cards, pieces, practice = await concurrently(
            self._reads,
            lambda db: rows(db, live_cards_statement()),
            lambda db: rows(db, live_card_pieces_statement()),
            practised,
        )
        return build_cards(cards, pieces, practice)


class InMemoryGrammar:
    """The repo's cards (content/grammar/): what the routes are tested
    against."""

    def __init__(self, cards: Iterable[LiveCard] | None = None) -> None:
        self.live = list(cards if cards is not None else repo_live_cards())
        self.reads = 0

    async def cards(self) -> list[LiveCard]:
        self.reads += 1
        return list(self.live)


def get_grammar_repo() -> GrammarRepository:
    return SqlGrammarRepository(get_sessionmaker())


@dataclass(frozen=True)
class GrammarSnapshot:
    live: tuple[LiveCard, ...]
    body: GrammarContent  # the set as an app without X-Pieces gets it
    _for_apps: OrderedDict = field(default_factory=OrderedDict, compare=False, repr=False)

    KEPT: ClassVar[int] = 24

    @property
    def version(self) -> str:
        return self.body.version

    def keys(self, more: More = NO_MORE) -> frozenset[str]:
        """The patterns that have a live card, as an app that gets `more` sees them."""
        return frozenset(c.card.key for c in self.live if goes_out(c.card.level, more))

    def for_app(self, can: Capability, v: int = 1, more: More = NO_MORE) -> dict:
        """The set `grammar` (`v` 2: `grammar.v2`) for an app that draws
        `can`, kept per capability."""
        v = min(max(v, 1), 2)
        key = (v, can, more)
        found = self._for_apps.get(key)
        if found is None:
            found = self._for_apps[key] = served_for(self.live, can, v, more)
            while len(self._for_apps) > self.KEPT:
                self._for_apps.popitem(last=False)
        else:
            self._for_apps.move_to_end(key)
        return found


class GrammarCache:
    """The cards, read at most once per `ttl` seconds (one read at a time);
    cleared with the topics' cache when content changed."""

    def __init__(self, ttl: float = 300.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.ttl = ttl
        self._clock = clock
        self._snapshot: GrammarSnapshot | None = None
        self._read_at = 0.0
        self._lock: asyncio.Lock | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    async def cards(self, load: Callable[[], Awaitable[list[LiveCard]]]) -> GrammarSnapshot:
        if self._fresh():
            return self._snapshot
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:
            self._lock, self._loop = asyncio.Lock(), loop
        async with self._lock:
            if self._fresh():
                return self._snapshot
            live = tuple(await load())
            self._snapshot = GrammarSnapshot(live, content_of([c.card for c in live]))
            self._read_at = self._clock()
            return self._snapshot

    def _fresh(self) -> bool:
        return self._snapshot is not None and self._clock() - self._read_at < self.ttl

    def clear(self) -> None:
        self._snapshot = None


_cache = GrammarCache()


def get_grammar_cache() -> GrammarCache:
    return _cache
