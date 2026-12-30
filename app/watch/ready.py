"""Before a call: does everything work that it will need? Costs nothing: no call is started
and no model is asked."""

import asyncio
import shutil
import time
from collections.abc import Awaitable, Callable

from openai import APIStatusError, AsyncOpenAI
from sqlalchemy import text

from app.core.config import Settings
from app.core.db import Base, get_sessionmaker
from app.watch.calls import WatchedCalls, folder_of
from app.watch.text import many

_WITHIN = 6.0


async def ready(settings: Settings, calls: WatchedCalls) -> list[dict]:
    """Each thing with its state: ok, look, bad."""
    return list(await asyncio.gather(
        _try("Whose calls are recorded", _whose, settings),
        _try("Who can open this page", _key, settings),
        _try("The log can be kept", _disk, settings),
        _try("Database", _database),
        _try("OpenAI", _openai, settings),
        _try("The app's own work in a call", _brain, settings),
    ))


async def _try(title: str, look: Callable[..., Awaitable[tuple[str, str]]], *args) -> dict:
    began = time.monotonic()
    try:
        async with asyncio.timeout(_WITHIN):
            state, says = await look(*args)
    except TimeoutError:
        state, says = "bad", f"No answer within {_WITHIN:.0f} s"
    except Exception as e:
        state, says = "bad", f"{type(e).__name__}: {e}"[:300]
    return {"title": title, "state": state, "says": says,
            "s": round(time.monotonic() - began, 2)}


async def _whose(settings: Settings) -> tuple[str, str]:
    if settings.watch_everyone:
        return "ok", "Everybody's who calls this server"
    if not settings.admin_user_ids:
        return "bad", "Nobody's: add your account to ADMIN_USER_IDS, or set WATCH_EVERYONE=true"
    return "ok", f"Only those of {many(len(settings.admin_user_ids), 'account')} (ADMIN_USER_IDS)"


async def _key(settings: Settings) -> tuple[str, str]:
    long = len(settings.watch_key.get_secret_value()) >= 16
    return ("ok", "Only who has the key") if long else (
        "look", "The key is short, it could be guessed: take 16 characters or more")


async def _disk(settings: Settings) -> tuple[str, str]:
    if not settings.watch_dir:
        return "look", "Only the last 20 calls, until the server restarts (no WATCH_DIR)"
    folder = folder_of(settings)

    def write() -> int:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        probe = folder / ".probe"
        probe.write_text("ok")
        probe.unlink()
        return shutil.disk_usage(folder).free

    free = await asyncio.to_thread(write) / 1e9
    sound = "with both voices" if settings.watch_audio else "without sound"
    return ("ok" if free > 2 else "look"), f"On disk, {sound}; {free:.0f} GB free"


async def _database() -> tuple[str, str]:
    began = time.monotonic()
    async with get_sessionmaker()() as db:
        there = {(r.table_name, r.column_name) for r in await db.execute(text(
            "select table_name, column_name from information_schema.columns "
            "where table_schema = 'public'"))}
    took = time.monotonic() - began
    if lacks := lacking(there):
        return "bad", f"Older than this server, a migration was not run. Missing: {listed(lacks)}"
    return ("ok" if took < 2 else "look"), (
        f"Answers in {round(1000 * took)} ms, and has everything this server needs")


def lacking(there: set[tuple[str, str]]) -> list[str]:
    """The tables and columns that this server uses and the database doesn't have."""
    tables = {table for table, _ in there}
    out = []
    for table in Base.metadata.sorted_tables:
        if table.name not in tables:
            out.append(table.name)
        else:
            out += [f"{table.name}.{c.name}" for c in table.columns
                    if (table.name, c.name) not in there]
    return out


def listed(names: list[str], most: int = 4) -> str:
    more = len(names) - most
    return ", ".join(names[:most]) + (f" and {more} more" if more > 0 else "")


async def _openai(settings: Settings) -> tuple[str, str]:
    """That the key is taken and knows the voice's model (its entry in the list is free)."""
    async with AsyncOpenAI(api_key=settings.openai_api_key.get_secret_value(),
                           max_retries=0, timeout=_WITHIN) as openai:
        try:
            await openai.models.retrieve(settings.live_model)
        except APIStatusError as e:
            if e.status_code in (401, 403):
                return "bad", "OpenAI does not accept the key"
            return "look", f"OpenAI answered {e.status_code} about {settings.live_model}"
    return "ok", f"The key works, {settings.live_model} is there"


async def _brain(settings: Settings) -> tuple[str, str]:
    if not settings.brain_enabled:
        return "bad", "Switched off (BRAIN_ENABLED): nothing is checked or looked up"
    on = ["checks sentences", "looks things up"]
    if settings.brain_whispers:
        on.append("sends silent notes")
    features = sorted({*settings.features, *settings.features_early})
    return ("ok" if settings.brain_whispers else "look"), (
        f"It {', '.join(on)}. Newer features: {', '.join(features) or 'none'}")
