"""The backend's check of pieces and compositions, and its timing.

**What a check is**: for a piece, its type's schema and rules
(app/pieces/checks.py), where it came from (the licence, for a piece from
outside), and, for a piece bound to a topic, what it points at there. For a
topic, its own fields, each of its pieces, and the composition's rules. The
result is the `check_report` the dashboard shows: plain words, with the
place.

**When it runs**: every `PIECES_CHECK_SECONDS` in every server instance
(`check_forever`), for what is new or changed: a piece or topic whose
`checked_checksum` differs from its `checksum`, or that was last checked
with another catalog. A Postgres advisory lock lets one instance do it at a
time. Then each instance compares the content's stamp and, when it moved,
forgets the content it keeps, so the next request reads what is live now. A
piece published in the dashboard is live within a minute or two, without
any command.

**Never in a learner's request**: requests only read what is live."""

import asyncio
import hashlib
import inspect
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from app.pieces import checks
from app.pieces.catalog import Catalog
from app.pieces.checks import Context, Piece, Report
from app.pieces.store import Checking, PieceStore

log = logging.getLogger(__name__)
Json = dict[str, Any]

BATCH = 500  # rows checked per round; what is left over is the next one's, a minute later

# The rules are code: when app/pieces/checks.py changes, everything is
# checked again, as when the catalog's files change.
CHECKS = hashlib.sha256(inspect.getsource(checks).encode()).hexdigest()[:8]


@dataclass(frozen=True)
class Checker:
    """The catalog and everything a check may know, put together once per
    round."""

    catalog: Catalog
    patterns: dict[str, str | None]  # the brain's patterns -> the level each counts from
    cards: frozenset[str]  # the patterns with a live grammar card
    lexicon: dict[str, frozenset[str]]
    allowed_licences: tuple[str, ...] | None = None  # families; None: the catalog's default
    spelling: frozenset[str] | None = None

    @property
    def stamp(self) -> str:
        """What a row was checked with (`checked_with`): the catalog's
        files, the rules' code and the lexicon. A row checked with another
        stamp is checked again."""
        return f"{self.catalog.hash}.{CHECKS}.{self.catalog.lexicon_hash[:6]}"

    def context(self, level: str | None = None) -> Context:
        return Context(level=level, patterns=self.patterns, cards=self.cards,
                       lexicon=self.lexicon, spelling=self.spelling)

    def report(self, found: Report) -> Json:
        """A report as `check_report` holds it."""
        return found.as_dict() | {"checked": True, "by": "backend",
                                  "catalog": self.catalog.hash, "checks": CHECKS}

    def piece(self, row: Json, beside: Sequence[Json] | None = None) -> Json:
        """One piece (a row of `pieces`); `beside`: for a bound piece, the
        words and dialogue of its topic, to hold what it points at to them."""
        found = self.catalog.check_piece(row["type"], row["v"], row["data"],
                                         self.context(row.get("level")))
        found += self.catalog.check_source(
            row.get("origin"), row.get("licence"), row.get("attribution"),
            list(self.allowed_licences) if self.allowed_licences is not None else None)
        kind = self.catalog.get(row["type"], row["v"])
        if (found.ok and beside is not None and kind is not None
                and kind.meta.get("points_at")):
            found += checks.check_pointers(
                Piece(type=row["type"], v=row["v"], data=row["data"]),
                [Piece(type=p["type"], v=p["v"], data=p["data"]) for p in beside
                 if self.catalog.check_piece(p["type"], p["v"], p["data"]).ok],
                topic_meta=self.catalog.versions["topic", 1].meta,
                ctx=self.context(row.get("level")))
        return self.report(found)

    def topic(self, fields: Json, composition: Sequence[Json]) -> Json:
        """A topic: its fields (`topic_fields`) and its pieces in order (each:
        id, type, v, data, optional, home: the topic a bound piece belongs
        to)."""
        pieces = [Piece(type=p["type"], v=p["v"], data=p["data"], id=p["id"],
                        optional=p["optional"], topic_id=p.get("home")) for p in composition]
        return self.report(self.catalog.check_topic(fields, pieces,
                                                    self.context(fields.get("level"))))

    def card(self, fields: Json, composition: Sequence[Json]) -> Json:
        """A grammar card: its fields (`grammar_card_fields`) and its pieces
        in order (each: id, type, v, data, role, home)."""
        pieces = [Piece(type=p["type"], v=p["v"], data=p["data"], id=p["id"],
                        role=p["role"], topic_id=p.get("home")) for p in composition]
        return self.report(self.catalog.check_card(fields, pieces, self.context()))


@dataclass(frozen=True)
class Round:
    """What one round checked."""

    pieces: int = 0
    pieces_refused: int = 0
    topics: int = 0
    topics_refused: int = 0
    cards: int = 0
    cards_refused: int = 0

    @property
    def any(self) -> bool:
        return bool(self.pieces or self.topics or self.cards)


async def check_rows(db: Checking, checker: Checker, pieces: Sequence[Json],
                     topics: Sequence[Json], cards: Sequence[Json] = ()) -> Round:
    """Checks these pieces, then these grammar cards, then these topics
    (whose check reads their pieces as they are now, and which cards are
    live now), and writes the reports."""
    wanted = checker.stamp
    counted = {"pieces": 0, "pieces_refused": 0, "topics": 0, "topics_refused": 0,
               "cards": 0, "cards_refused": 0}

    def count(kind: str, report: Json) -> None:
        counted[kind] += 1
        counted[f"{kind}_refused"] += not report["ok"]

    for row in pieces:
        report = checker.piece(row)
        if await db.write_piece(row["id"], row["checksum"], report, wanted):
            count("pieces", report)
    composed = await db.card_composition([c["pattern_key"] for c in cards]) if cards else {}
    for card in cards:
        report = checker.card(card["fields"], composed.get(card["pattern_key"], []))
        if await db.write_card(card["pattern_key"], card["checksum"], report, wanted):
            count("cards", report)
    if topics:
        # A card checked just now may have gone live, or off.
        checker = replace(checker, cards=frozenset(await db.live_cards()))
    composed = await db.composition([t["id"] for t in topics]) if topics else {}
    for topic in topics:
        report = checker.topic(topic["fields"], composed.get(topic["id"], []))
        if await db.write_topic(topic["id"], topic["checksum"], report, wanted):
            count("topics", report)
    return Round(**counted)


async def check_all(db: Checking, checker: Checker, batch: int = BATCH) -> Round:
    """Checks what needs it: what is new or changed, or was last checked
    with another catalog or other rules."""
    pieces = await db.unchecked_pieces(checker.stamp, batch)
    cards = await db.unchecked_cards(checker.stamp, batch)
    return await check_rows(db, checker, pieces,
                            await db.unchecked_topics(checker.stamp, batch), cards)


async def check_round(store: PieceStore, checker: Checker) -> Round | None:
    """One round, if no other instance is at it (then None)."""
    return await store.checking(lambda db: check_all(db, checker))


async def lexicon_of(catalog: Catalog, store: PieceStore) -> dict[str, frozenset[str]]:
    """The nouns the catalog knows and those of the live `words` pieces."""
    nouns = {noun: set(articles) for noun, articles in catalog.nouns().items()}
    for noun, articles in (await store.nouns()).items():
        nouns.setdefault(noun, set()).update(articles)
    return {noun: frozenset(articles) for noun, articles in nouns.items()}


async def checker_for(settings, store: PieceStore, catalog: Catalog | None = None) -> Checker:
    """The checker as this server is set up: the brain's patterns, the
    grammar cards that are live, the nouns known, the licences allowed."""
    from app.brain.catalog import CATALOG
    from app.pieces.catalog import catalog as the_catalog

    catalog = catalog or the_catalog()
    return Checker(
        catalog=catalog,
        patterns={key: (p.min_level.value if p.min_level else None)
                  for key, p in CATALOG.items()},
        cards=frozenset(await store.live_cards()),
        lexicon=await lexicon_of(catalog, store),
        allowed_licences=tuple(settings.allowed_licences) or None,
        spelling=catalog.words())


class Ticker:
    """One instance's periodic work: check (if it gets the lock), then
    forget the kept content when the stamp moved."""

    def __init__(self, store: PieceStore, make_checker, forget) -> None:
        self._store = store
        self._make_checker = make_checker  # async () -> Checker
        self._forget = forget  # () -> None: clears the content cache
        self._stamp: str | None = None
        self.rounds = 0

    async def tick(self) -> Round | None:
        done = await check_round(self._store, await self._make_checker())
        self.rounds += 1
        if done is not None and done.any:
            log.info("pieces: checked %d pieces (%d with errors), %d grammar cards (%d), "
                     "%d topics (%d)", done.pieces, done.pieces_refused, done.cards,
                     done.cards_refused, done.topics, done.topics_refused)
        stamp = await self._store.stamp()
        if self._stamp is not None and stamp != self._stamp:
            self._forget()
        self._stamp = stamp
        return done


async def check_forever(ticker: Ticker, every: float) -> None:
    while True:
        try:
            await ticker.tick()
        except Exception:
            log.warning("pieces: the check failed", exc_info=True)
        await asyncio.sleep(every)
