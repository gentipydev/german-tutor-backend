"""The pieces in the database, for the backend's own work on them: the
periodic check, the admin route and scripts/pieces.py. (What learners get is
read in app/topics/repository.py: only what is live.)

Each call is one short session. Writes say who they are with a session
setting the triggers read (supabase/migrations/20261218100200_pieces.sql):
the check `app.pieces_check`, the seed `app.pieces_seed`."""

import json
from collections.abc import Awaitable, Callable, Sequence
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.db import get_sessionmaker

Json = dict[str, Any]

# pg_try_advisory_xact_lock's key for the check: one instance at a time.
CHECK_LOCK = 7_243_150_122
PIECE_COLUMNS = ("id, type, v, data, topic_id, level::text as level, origin, licence, "
                 "attribution, status, owner, checksum, rev")


class PieceStore(Protocol):
    async def stamp(self) -> str:
        """A short text that changes whenever content or the catalog does."""

    async def checking(self, work: "Callable[[Checking], Awaitable[Any]]") -> Any:
        """Runs `work` as the one instance that checks now; None (without
        running it) when another one is at it."""

    async def piece(self, piece_id: str) -> Json | None:
        """One piece as stored, whatever its status."""

    async def topic_items(self, topic_id: str, but: str | None = None) -> list[Json]:
        """A topic's pieces that hold items others point at (its words and
        dialogue), as they are now; without the piece `but`."""

    async def nouns(self) -> dict[str, set[str]]:
        """The nouns of the live `words` pieces, each with its article(s)."""

    async def live_cards(self) -> set[str]:
        """The patterns that have a live grammar card."""


class Checking(Protocol):
    """What the instance that holds the lock may do."""

    async def unchecked_pieces(self, catalog_hash: str, limit: int) -> list[Json]: ...
    async def write_piece(self, piece_id: str, checksum: str, report: Json,
                          catalog_hash: str) -> bool: ...
    async def unchecked_topics(self, catalog_hash: str, limit: int) -> list[Json]: ...
    async def pieces(self, ids: Sequence[str] | None = None,
                     batch: str | None = None) -> list[Json]: ...
    async def topics(self, piece_ids: Sequence[str] | None = None) -> list[Json]: ...
    async def composition(self, topic_ids: Sequence[str]) -> dict[str, list[Json]]: ...
    async def write_topic(self, topic_id: str, checksum: str, report: Json,
                          catalog_hash: str) -> bool: ...
    async def unchecked_cards(self, catalog_hash: str, limit: int) -> list[Json]: ...
    async def cards(self, piece_ids: Sequence[str] | None = None) -> list[Json]: ...
    async def card_composition(self, keys: Sequence[str]) -> dict[str, list[Json]]: ...
    async def write_card(self, pattern_key: str, checksum: str, report: Json,
                         catalog_hash: str) -> bool: ...
    async def live_cards(self) -> set[str]: ...


def unchecked_pieces_statement():
    """Pieces whose check isn't for their current content, or was made with
    another catalog. Retired ones are left alone."""
    return text(
        f"select {PIECE_COLUMNS} from public.pieces "
        "where status <> 'retired' and (checked_checksum is distinct from checksum "
        "or checked_with is distinct from :catalog) order by updated_at, id limit :limit")


def write_piece_statement():
    """The check's result, only if the content is still the one checked."""
    return text(
        "update public.pieces set checked_checksum = :checksum, checked_at = now(), "
        "checked_with = :catalog, check_report = cast(:report as jsonb) "
        "where id = :id and checksum = :checksum")


def unchecked_topics_statement():
    """Topics to check: changed, checked with another stamp, or refused for
    a grammar card that wasn't live (it may be by now: nothing else would
    bring such a topic back to the check)."""
    return text(
        "select t.id, public.topic_fields(t) as fields, t.checksum, t.status "
        "from public.topics t where t.status <> 'retired' "
        "and (t.checked_checksum is distinct from t.checksum "
        "or t.checked_with is distinct from :catalog "
        "or t.check_report @> '{\"errors\": [{\"rule\": \"grammar_needs_a_live_card\"}]}') "
        "order by t.position limit :limit")


def unchecked_cards_statement():
    return text(
        "select c.pattern_key, public.grammar_card_fields(c) as fields, c.checksum, c.status "
        "from public.grammar_cards c where c.status <> 'retired' "
        "and (c.checked_checksum is distinct from c.checksum "
        "or c.checked_with is distinct from :catalog) order by c.position limit :limit")


def card_composition_statement():
    return text(
        "select g.pattern_key, g.role, p.id, p.type, p.v, p.data, p.topic_id as home "
        "from public.grammar_card_pieces g join public.pieces p on p.id = g.piece_id "
        "where g.pattern_key = any(:keys) order by g.pattern_key, g.position")


def write_card_statement():
    return text(
        "update public.grammar_cards set checked_checksum = :checksum, checked_at = now(), "
        "checked_with = :catalog, check_report = cast(:report as jsonb) "
        "where pattern_key = :key and checksum = :checksum")


LIVE_CARDS = "select pattern_key from public.grammar_cards_live"


def composition_statement():
    return text(
        "select c.topic_id, c.optional, p.id, p.type, p.v, p.data, p.topic_id as home "
        "from public.topic_pieces c join public.pieces p on p.id = c.piece_id "
        "where c.topic_id = any(:ids) order by c.topic_id, c.position")


def write_topic_statement():
    return text(
        "update public.topics set checked_checksum = :checksum, checked_at = now(), "
        "checked_with = :catalog, check_report = cast(:report as jsonb) "
        "where id = :id and checksum = :checksum")


class _SqlChecking:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def unchecked_pieces(self, catalog_hash: str, limit: int) -> list[Json]:
        rows = await self._db.execute(unchecked_pieces_statement(),
                                      {"catalog": catalog_hash, "limit": limit})
        return [dict(r) for r in rows.mappings()]

    async def write_piece(self, piece_id: str, checksum: str, report: Json,
                          catalog_hash: str) -> bool:
        done = await self._db.execute(write_piece_statement(), {
            "id": piece_id, "checksum": checksum, "catalog": catalog_hash,
            "report": json.dumps(report, ensure_ascii=False)})
        return done.rowcount == 1

    async def unchecked_topics(self, catalog_hash: str, limit: int) -> list[Json]:
        rows = await self._db.execute(unchecked_topics_statement(),
                                      {"catalog": catalog_hash, "limit": limit})
        return [dict(r) for r in rows.mappings()]

    async def pieces(self, ids: Sequence[str] | None = None,
                     batch: str | None = None) -> list[Json]:
        """Pieces by id or batch, or all of them, whatever their check says
        (retired ones too when asked for by id)."""
        where, params = "status <> 'retired'", {}
        if ids is not None:
            where, params = "id = any(:ids)", {"ids": list(ids)}
        elif batch is not None:
            where, params = "batch = :batch and status <> 'retired'", {"batch": batch}
        rows = await self._db.execute(
            text(f"select {PIECE_COLUMNS} from public.pieces where {where} order by id"),
            params)
        return [dict(r) for r in rows.mappings()]

    async def topics(self, piece_ids: Sequence[str] | None = None) -> list[Json]:
        """Every topic that isn't retired, or those that hold one of
        `piece_ids`."""
        where, params = "", {}
        if piece_ids is not None:
            where = ("and exists (select 1 from public.topic_pieces c where "
                     "c.topic_id = t.id and c.piece_id = any(:ids))")
            params = {"ids": list(piece_ids)}
        rows = await self._db.execute(text(
            "select t.id, public.topic_fields(t) as fields, t.checksum, t.status "
            f"from public.topics t where t.status <> 'retired' {where} order by t.position"),
            params)
        return [dict(r) for r in rows.mappings()]

    async def composition(self, topic_ids: Sequence[str]) -> dict[str, list[Json]]:
        rows = await self._db.execute(composition_statement(), {"ids": list(topic_ids)})
        out: dict[str, list[Json]] = {topic_id: [] for topic_id in topic_ids}
        for row in rows.mappings():
            out[row["topic_id"]].append(dict(row))
        return out

    async def write_topic(self, topic_id: str, checksum: str, report: Json,
                          catalog_hash: str) -> bool:
        done = await self._db.execute(write_topic_statement(), {
            "id": topic_id, "checksum": checksum, "catalog": catalog_hash,
            "report": json.dumps(report, ensure_ascii=False)})
        return done.rowcount == 1


    async def unchecked_cards(self, catalog_hash: str, limit: int) -> list[Json]:
        rows = await self._db.execute(unchecked_cards_statement(),
                                      {"catalog": catalog_hash, "limit": limit})
        return [dict(r) for r in rows.mappings()]

    async def cards(self, piece_ids: Sequence[str] | None = None) -> list[Json]:
        """Every card that isn't retired, or those that hold one of
        `piece_ids`."""
        where, params = "", {}
        if piece_ids is not None:
            where = ("and exists (select 1 from public.grammar_card_pieces g where "
                     "g.pattern_key = c.pattern_key and g.piece_id = any(:ids))")
            params = {"ids": list(piece_ids)}
        rows = await self._db.execute(text(
            "select c.pattern_key, public.grammar_card_fields(c) as fields, c.checksum, "
            f"c.status from public.grammar_cards c where c.status <> 'retired' {where} "
            "order by c.position"), params)
        return [dict(r) for r in rows.mappings()]

    async def card_composition(self, keys: Sequence[str]) -> dict[str, list[Json]]:
        rows = await self._db.execute(card_composition_statement(), {"keys": list(keys)})
        out: dict[str, list[Json]] = {key: [] for key in keys}
        for row in rows.mappings():
            out[row["pattern_key"]].append(dict(row))
        return out

    async def write_card(self, pattern_key: str, checksum: str, report: Json,
                         catalog_hash: str) -> bool:
        done = await self._db.execute(write_card_statement(), {
            "key": pattern_key, "checksum": checksum, "catalog": catalog_hash,
            "report": json.dumps(report, ensure_ascii=False)})
        return done.rowcount == 1

    async def live_cards(self) -> set[str]:
        return {r.pattern_key for r in await self._db.execute(text(LIVE_CARDS))}


class SqlPieceStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def live_cards(self) -> set[str]:
        async with self._sessions() as db:
            return {r.pattern_key for r in await db.execute(text(LIVE_CARDS))}

    async def stamp(self) -> str:
        async with self._sessions() as db:
            return await db.scalar(text("select public.pieces_stamp()"))

    async def checking(self, work: Callable[[Checking], Awaitable[Any]]) -> Any:
        async with self._sessions() as db, db.begin():
            if not await db.scalar(text("select pg_try_advisory_xact_lock(:key)"),
                                   {"key": CHECK_LOCK}):
                return None
            await db.execute(text("select set_config('app.pieces_check', 'on', true)"))
            return await work(_SqlChecking(db))

    async def rows(self, sql: str, **params) -> list[Json]:
        """A read, as rows (for scripts/pieces.py)."""
        async with self._sessions() as db:
            return [dict(r) for r in (await db.execute(text(sql), params)).mappings()]

    async def write(self, statements: Sequence[tuple[str, Json]], *,
                    as_seed: bool = False) -> list[int]:
        """Statements in one transaction, as a hand or as the seed; how many
        rows each changed (for scripts/pieces.py)."""
        async with self._sessions() as db, db.begin():
            if as_seed:
                await db.execute(text("select set_config('app.pieces_seed', 'on', true)"))
            return [(await db.execute(text(sql), params)).rowcount
                    for sql, params in statements]

    async def piece(self, piece_id: str) -> Json | None:
        async with self._sessions() as db:
            row = (await db.execute(
                text(f"select {PIECE_COLUMNS}, check_report from public.pieces where id = :id"),
                {"id": piece_id})).mappings().first()
        return dict(row) if row is not None else None

    async def topic_items(self, topic_id: str, but: str | None = None) -> list[Json]:
        async with self._sessions() as db:
            rows = await db.execute(text(
                "select id, type, v, data from public.pieces where topic_id = :topic "
                "and type in ('words', 'dialogue') and status <> 'retired' "
                "and id is distinct from :but order by type, id"),
                {"topic": topic_id, "but": but})
            return [dict(r) for r in rows.mappings()]

    async def nouns(self) -> dict[str, set[str]]:
        async with self._sessions() as db:
            rows = await db.execute(text(
                "select w ->> 'de' as de, w ->> 'article' as article "
                "from public.pieces_live p, jsonb_array_elements(p.data -> 'words') w "
                "where p.type = 'words' and w ? 'article'"))
            out: dict[str, set[str]] = {}
            for row in rows:
                out.setdefault(row.de, set()).add(row.article)
            return out


def get_piece_store() -> PieceStore:
    return SqlPieceStore(get_sessionmaker())
