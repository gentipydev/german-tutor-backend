import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import client_config, health, live, me
from app.core.db import dispose_engine

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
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
    app.include_router(health.router)
    app.include_router(client_config.router, prefix="/v1")
    app.include_router(me.router, prefix="/v1")
    app.include_router(live.router, prefix="/v1")
    return app


app = create_app()
