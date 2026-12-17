import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import (
    bootstrap,
    calls,
    client_config,
    content,
    course_state,
    health,
    live,
    me,
    notebook,
    topics,
)
from app.brain.llm import text_model_for
from app.brain.repository import get_memory_repo
from app.brain.review import get_jobs, spawner, sweep_forever
from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.http_cache import ConditionalGet

log = logging.getLogger(__name__)

# How long session reviews may finish when the server stops; the rest are
# given back and picked up at the next start.
DRAIN_SECONDS = 20


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    sweeper = None
    if settings.brain_enabled:
        repo = app.dependency_overrides.get(get_memory_repo, get_memory_repo)()
        spawn = spawner(repo, text_model_for(settings), settings)
        sweeper = asyncio.create_task(sweep_forever(repo, spawn))
    yield
    if sweeper is not None:
        sweeper.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sweeper
    await get_jobs().drain(DRAIN_SECONDS)
    await dispose_engine()


async def _database_unavailable(_: Request, exc: Exception) -> JSONResponse:
    log.error("database error: %r", exc)
    return JSONResponse(
        {"detail": "database unavailable"}, status.HTTP_503_SERVICE_UNAVAILABLE
    )


def create_app() -> FastAPI:
    app = FastAPI(title="German Tutor Backend", lifespan=lifespan)
    app.add_exception_handler(SQLAlchemyError, _database_unavailable)
    app.add_exception_handler(ConnectionError, _database_unavailable)
    # ETags and 304s for every GET under /v1, Server-Timing for every answer.
    app.add_middleware(ConditionalGet)
    app.include_router(health.router)
    app.include_router(client_config.router, prefix="/v1")
    app.include_router(me.router, prefix="/v1")
    app.include_router(live.router, prefix="/v1")
    app.include_router(notebook.router, prefix="/v1")
    app.include_router(topics.router, prefix="/v1")
    app.include_router(content.router, prefix="/v1")
    app.include_router(bootstrap.router, prefix="/v1")
    app.include_router(calls.router, prefix="/v1")
    app.include_router(course_state.router, prefix="/v1")
    return app


app = create_app()
