"""The Postgres connection (Supabase). The schema lives in
`supabase/migrations/`; the models in this app only mirror it.

Each repository call opens and closes its own short session, so a long live
WebSocket never holds a pooled connection.

Work that only reads uses `read_only(sessions)`: the same pool without
transactions, so a read costs no BEGIN or ROLLBACK round trip. Under READ
COMMITTED (Postgres's default, and ours) each statement takes its own snapshot
inside a transaction too, so a read sees exactly what it saw before.

`concurrently` runs independent reads at once, each on its own connection:
asyncpg runs one statement at a time per connection.

The database work of each request is counted (`DbWork`, read by
app/core/http_cache.py for the `Server-Timing` header)."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any, ClassVar, TypeVar

from sqlalchemy import DateTime, event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

T = TypeVar("T")


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        datetime: DateTime(timezone=True),
    }


@dataclass
class DbWork:
    """One request's database work: how many statements, how long they took,
    and whether a write answered from its idempotency key (a replay)."""

    statements: int = 0
    seconds: float = 0.0
    replayed: bool = False


# Set per request by the HTTP middleware; None outside a request.
db_work: ContextVar[DbWork | None] = ContextVar("db_work", default=None)


def _count(engine) -> None:
    sync = engine.sync_engine

    @event.listens_for(sync, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        conn.info["sprechi_t0"] = time.perf_counter()

    @event.listens_for(sync, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):
        work = db_work.get()
        start = conn.info.pop("sprechi_t0", None)
        if work is not None and start is not None:
            work.statements += 1
            work.seconds += time.perf_counter() - start


@lru_cache
def get_engine():
    """The pool. Its connections rest in autocommit, so the ping that checks
    one before each use is a single round trip (in a transaction, SQLAlchemy's
    asyncpg ping is BEGIN, ping, ROLLBACK: three). Each session then takes
    the isolation it asks for (`get_sessionmaker`, `read_only`)."""
    settings = get_settings()
    engine = create_async_engine(
        settings.async_database_url,
        isolation_level="AUTOCOMMIT",
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_recycle=settings.db_pool_recycle,
        pool_pre_ping=True,
        connect_args={"command_timeout": settings.db_command_timeout},
    )
    _count(engine)
    return engine


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Sessions with transactions (READ COMMITTED, Postgres's default): every
    write, and every read that predates `read_only`."""
    writes = get_engine().execution_options(isolation_level="READ COMMITTED")
    return async_sessionmaker(writes, expire_on_commit=False)


@lru_cache
def get_read_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Sessions without transactions, on the pool's own autocommit: for work
    that only reads (a ping and the statements, no BEGIN or ROLLBACK)."""
    return async_sessionmaker(get_engine(), expire_on_commit=False)


def read_only(sessions: async_sessionmaker[AsyncSession]) -> async_sessionmaker[AsyncSession]:
    """`sessions`' database without transactions, for reads. The app's own
    sessions read through `get_read_sessionmaker`; any other (a script's, a
    check's) through its engine in autocommit."""
    if get_sessionmaker.cache_info().currsize and sessions is get_sessionmaker():
        return get_read_sessionmaker()
    return async_sessionmaker(sessions.kw["bind"].execution_options(isolation_level="AUTOCOMMIT"),
                              expire_on_commit=False)


async def concurrently(
    sessions: async_sessionmaker[AsyncSession],
    *work: Callable[[AsyncSession], Awaitable[Any]],
    limit: int = 4,
) -> list[Any]:
    """Runs each read on its own session at the same time, at most `limit`
    connections at once; the results in the order given."""
    gate = asyncio.Semaphore(limit)

    async def one(fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
        async with gate, sessions() as db:
            return await fn(db)

    return list(await asyncio.gather(*(one(fn) for fn in work)))


def mark_replayed() -> None:
    """The write answered from its idempotency key (the route's response says
    so in `Idempotent-Replayed`)."""
    work = db_work.get()
    if work is not None:
        work.replayed = True


async def dispose_engine() -> None:
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    get_read_sessionmaker.cache_clear()
