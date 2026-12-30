import asyncio
import contextlib
import logging
import signal
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from types import FrameType

from fastapi import FastAPI, Request, status
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import (
    admin,
    appointments,
    bootstrap,
    calls,
    chat,
    client_config,
    content,
    course_state,
    exam,
    facts,
    health,
    letters,
    live,
    me,
    notebook,
    numbers,
    say_again,
    shop,
    topics,
)
from app.brain.llm import text_model_for
from app.brain.repository import get_memory_repo
from app.brain.review import get_jobs, spawner, sweep_forever
from app.chat.repository import close_quiet_forever, get_chats
from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.http_cache import ConditionalGet
from app.facts.repository import forget_expired_forever, get_facts
from app.content.topics import get_content_cache
from app.grammar.cards import get_grammar_cache, get_grammar_repo
from app.letters.desk import Desk, mark_left_behind_forever
from app.letters.repository import get_letters
from app.live.extras import get_extras
from app.live.running import get_running_calls
from app.pieces.service import Ticker, check_forever, checker_for
from app.pieces.store import get_piece_store
from app.sessions.forget import forget_forever, get_transcripts
from app.watch import routes as watch
from app.watch.calls import Troubles, get_watched_calls
from app.watch.seen import SeenRequests

log = logging.getLogger(__name__)

# How long session reviews may finish when the server stops; the rest are
# given back and picked up at the next start.
DRAIN_SECONDS = 20


def _when_told_to_stop(do: Callable[[], None], how: signal.Signals = signal.SIGTERM) -> None:
    """Calls `do` as soon as the server is told to stop (a deploy). The end of
    the lifespan is too late: it only comes when every route is through."""
    uvicorns = signal.getsignal(how)
    if not callable(uvicorns):
        return
    loop = asyncio.get_running_loop()

    def stop(number: int, frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(do)
        uvicorns(number, frame)

    with contextlib.suppress(ValueError):  # not in the main thread: a test
        signal.signal(how, stop)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    _when_told_to_stop(app.dependency_overrides.get(get_running_calls, get_running_calls)().stop)
    watched = app.dependency_overrides.get(get_watched_calls, get_watched_calls)()
    troubles = Troubles(watched) if settings.watch_key is not None else None
    if troubles is not None:
        # (uvicorn's log keeps to itself: what broke in a route is only there.)
        for name in ("", "uvicorn"):
            logging.getLogger(name).addHandler(troubles)
        # A page that is open would hold up the end of the server, also after Ctrl-C.
        for how in (signal.SIGTERM, signal.SIGINT):
            _when_told_to_stop(watched.stop, how)
    sweeper = None
    if settings.brain_enabled:
        repo = app.dependency_overrides.get(get_memory_repo, get_memory_repo)()
        extras = app.dependency_overrides.get(get_extras, get_extras)()
        spawn = spawner(repo, text_model_for(settings), settings, extras=extras)
        sweeper = asyncio.create_task(sweep_forever(repo, spawn))
    checking = None
    if settings.pieces_check_seconds > 0:
        # The pieces' periodic check (app/pieces/service.py). With it running,
        # the kept content is forgotten when content changed, not by age: a
        # piece being checked is never dropped in between.
        store = app.dependency_overrides.get(get_piece_store, get_piece_store)()
        cache = app.dependency_overrides.get(get_content_cache, get_content_cache)()
        cards = app.dependency_overrides.get(get_grammar_cache, get_grammar_cache)()
        cache.ttl = cards.ttl = float("inf")

        def forget() -> None:
            cache.clear()
            cards.clear()

        ticker = Ticker(store, lambda: checker_for(settings, store), forget)
        checking = asyncio.create_task(check_forever(ticker, settings.pieces_check_seconds))
    forgetting = None
    if settings.keep_transcripts_days is not None:
        transcripts = app.dependency_overrides.get(get_transcripts, get_transcripts)()
        forgetting = asyncio.create_task(forget_forever(
            transcripts, timedelta(days=settings.keep_transcripts_days)))
    expiring = None
    if {"facts", "appointments"} & {*settings.features, *settings.features_early}:
        facts = app.dependency_overrides.get(get_facts, get_facts)()
        expiring = asyncio.create_task(forget_expired_forever(facts))
    closing = None
    if "chat" in {*settings.features, *settings.features_early}:
        chats = app.dependency_overrides.get(get_chats, get_chats)()
        closing = asyncio.create_task(close_quiet_forever(
            chats, timedelta(hours=settings.chat_quiet_hours)))
    marking = None
    if "letters" in {*settings.features, *settings.features_early}:
        marking = asyncio.create_task(mark_left_behind_forever(Desk(
            settings, app.dependency_overrides.get(get_letters, get_letters)(),
            text_model_for(settings), get_jobs(),
            app.dependency_overrides.get(get_grammar_repo, get_grammar_repo)(),
            app.dependency_overrides.get(get_grammar_cache, get_grammar_cache)())))
    yield
    for task in (sweeper, checking, forgetting, expiring, closing, marking):
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    await get_jobs().drain(DRAIN_SECONDS)
    await watched.finish()
    if troubles is not None:
        for name in ("", "uvicorn"):
            logging.getLogger(name).removeHandler(troubles)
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
    # Around it, so that an ETag is always that of the plain answer: a set of
    # content is a fifth of its size on the way to a phone.
    app.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=6)
    app.add_middleware(SeenRequests, calls=get_watched_calls())
    app.include_router(health.router)
    app.include_router(watch.router)
    app.include_router(client_config.router, prefix="/v1")
    app.include_router(me.router, prefix="/v1")
    app.include_router(live.router, prefix="/v1")
    app.include_router(notebook.router, prefix="/v1")
    app.include_router(say_again.router, prefix="/v1")
    app.include_router(topics.router, prefix="/v1")
    app.include_router(content.router, prefix="/v1")
    app.include_router(bootstrap.router, prefix="/v1")
    app.include_router(calls.router, prefix="/v1")
    app.include_router(course_state.router, prefix="/v1")
    app.include_router(admin.router, prefix="/v1")
    for feature in (appointments, chat, exam, facts, letters, numbers, shop):
        app.include_router(feature.router, prefix="/v1")
    return app


app = create_app()
