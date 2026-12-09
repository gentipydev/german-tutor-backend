"""The Postgres connection (Supabase). The schema lives in
`supabase/migrations/`; the models in this app only mirror it.

Each repository call opens and closes its own short session, so a long live
WebSocket never holds a pooled connection."""

from datetime import datetime
from functools import lru_cache
from typing import Any, ClassVar

from sqlalchemy import DateTime
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        datetime: DateTime(timezone=True),
    }


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(
        get_settings().async_database_url,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
    )
    return async_sessionmaker(engine, expire_on_commit=False)


async def dispose_engine() -> None:
    if get_sessionmaker.cache_info().currsize:
        await get_sessionmaker().kw["bind"].dispose()
        get_sessionmaker.cache_clear()
