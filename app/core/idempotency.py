"""Safe retries: a write sent with an `Idempotency-Key` header is done once.
Sent again with the same key, it gets the same answer and changes nothing,
however often the app retries (a lost answer, a restart, a flaky network).

The key and the write's result are stored in `idempotency_keys`
(supabase/migrations/20261216120000_idempotency_and_edit_times.sql) **in the
write's own transaction**: `claim` inserts the key first, so a second request
with the same key waits on its unique index until the first commits, then
reads the stored result. A crash before the commit leaves neither the write
nor the key, so the retry simply does it.

Keys belong to one learner (the table's key is the learner and the key): one
learner's key never answers another's request. The same key with another
request (another route, topic or body) is refused (422). A learner's keys are
kept 48 hours; older ones go with their next keyed write."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import Header, HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import mark_replayed
from app.core.models import IdempotencyKeyRow

HEADER = "Idempotency-Key"
KEEP_FOR = timedelta(hours=48)
_KEY = re.compile(r"^[A-Za-z0-9_.:\-]{8,128}$")


@dataclass(frozen=True)
class Idem:
    """One keyed write: whose, the key, and what was asked (`fingerprint`)."""

    learner_id: UUID
    key: str
    fingerprint: str


class KeyProblem(Exception):
    """A key that can't be used for this request (`http()` says why)."""

    def http(self) -> HTTPException:
        raise NotImplementedError


class KeyReused(KeyProblem):
    """The key was used before for a different request."""

    def http(self) -> HTTPException:
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                             f"this {HEADER} was used for another request")


class KeyInFlight(KeyProblem):
    """The key's write is still under way (or never kept its result): try
    again later. Only possible if a write's key were kept without its result,
    which one transaction rules out; never written twice either way."""

    def http(self) -> HTTPException:
        return HTTPException(status.HTTP_409_CONFLICT,
                             f"this {HEADER}'s request is still under way")


def fingerprint(method: str, path: str, body: Any) -> str:
    """The request a key stands for: its method, path and body, canonical."""
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, default=str)
    return hashlib.sha256(f"{method} {path}\n{canonical}".encode()).hexdigest()


def idempotency_key(
    key: Annotated[str | None, Header(alias=HEADER)] = None,
) -> str | None:
    """The request's key (a route dependency); None without one."""
    if key is None:
        return None
    if not _KEY.match(key):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"{HEADER} must be 8 to 128 letters, digits or _.:-")
    return key


# ---- Statements (tests/test_idempotency_sql.py) ------------------------------------

def claim_statement(idem: Idem):
    return (pg_insert(IdempotencyKeyRow)
            .values(learner_id=idem.learner_id, key=idem.key,
                    fingerprint=idem.fingerprint)
            .on_conflict_do_nothing(index_elements=[IdempotencyKeyRow.learner_id,
                                                    IdempotencyKeyRow.key])
            .returning(IdempotencyKeyRow.key))


def stored_statement(idem: Idem):
    k = IdempotencyKeyRow
    return (select(k.fingerprint, k.response)
            .where(k.learner_id == idem.learner_id, k.key == idem.key))


def remember_statement(idem: Idem, result: dict):
    k = IdempotencyKeyRow
    return (update(k).where(k.learner_id == idem.learner_id, k.key == idem.key)
            .values(response=result))


def forget_old_statement(learner_id: UUID, now: datetime):
    k = IdempotencyKeyRow
    return delete(k).where(k.learner_id == learner_id, k.created_at < now - KEEP_FOR)


# ---- In a write's transaction ------------------------------------------------------

async def claim(db: AsyncSession, idem: Idem | None) -> dict | None:
    """None: go ahead with the write (then `remember` its result). Otherwise
    the result stored for this key: answer with it, write nothing. Raises
    KeyReused if the key stood for another request, KeyInFlight if its result
    isn't there."""
    if idem is None:
        return None
    if (await db.execute(claim_statement(idem))).first() is not None:
        return None
    row = (await db.execute(stored_statement(idem))).one()
    if row.fingerprint != idem.fingerprint:
        raise KeyReused(idem.key)
    if row.response is None:
        raise KeyInFlight(idem.key)
    mark_replayed()
    return row.response


async def remember(db: AsyncSession, idem: Idem | None, result: dict) -> None:
    if idem is None:
        return
    await db.execute(remember_statement(idem, result))
    await db.execute(forget_old_statement(idem.learner_id, datetime.now(UTC)))


# ---- In memory (tests) ---------------------------------------------------------------

class InMemoryKeys:
    """The same over a dict, for the in-memory repositories: one instance is
    shared by all of them, as the table is."""

    def __init__(self) -> None:
        self.rows: dict[tuple[UUID, str], tuple[str, dict | None]] = {}

    def claim(self, idem: Idem | None) -> dict | None:
        if idem is None:
            return None
        stored = self.rows.get((idem.learner_id, idem.key))
        if stored is None:
            self.rows[(idem.learner_id, idem.key)] = (idem.fingerprint, None)
            return None
        if stored[0] != idem.fingerprint:
            raise KeyReused(idem.key)
        if stored[1] is None:
            raise KeyInFlight(idem.key)
        mark_replayed()
        return stored[1]

    def remember(self, idem: Idem | None, result: dict) -> None:
        if idem is not None:
            self.rows[(idem.learner_id, idem.key)] = (idem.fingerprint, result)

    def forget(self, idem: Idem | None) -> None:
        """The write failed before its result was kept: the key is free again,
        as a rolled-back transaction leaves it."""
        if idem is None:
            return
        stored = self.rows.get((idem.learner_id, idem.key))
        if stored is not None and stored[1] is None:
            del self.rows[(idem.learner_id, idem.key)]
