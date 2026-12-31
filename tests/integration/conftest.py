"""Tests against a real Postgres: the local Supabase database
(`supabase db start` in this repo, port 54322), never the hosted one. Another local
one, beside it: `LOCAL_DB_PORT=54722`.

They are skipped when it isn't running or doesn't have the piece catalog's
migrations (`supabase db reset`). Each test runs in a transaction that is
rolled back, so the database is left as it was; the migration tests
(test_pieces_move.py) reset it and run only when asked
(`PIECES_DB_RESET=1`)."""

import asyncio
import os
import socket
from typing import Any

import asyncpg
import pytest

HOST, PORT = "127.0.0.1", int(os.environ.get("LOCAL_DB_PORT", "54322"))
LOCAL = f"postgresql://postgres:postgres@{HOST}:{PORT}/postgres"
LOCAL_ASYNC = f"postgresql+asyncpg://postgres:postgres@{HOST}:{PORT}/postgres"


def local_database_is_up() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=0.5):
            return True
    except OSError:
        return False


class Db:
    """One connection to the local database, with plain calls."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.conn: asyncpg.Connection = self.run(asyncpg.connect(LOCAL))

    def run(self, awaitable) -> Any:
        return self.loop.run_until_complete(awaitable)

    def exec(self, sql: str, *args) -> str:
        return self.run(self.conn.execute(sql, *args))

    def rows(self, sql: str, *args) -> list[dict]:
        return [dict(r) for r in self.run(self.conn.fetch(sql, *args))]

    def row(self, sql: str, *args) -> dict | None:
        found = self.run(self.conn.fetchrow(sql, *args))
        return dict(found) if found is not None else None

    def val(self, sql: str, *args) -> Any:
        return self.run(self.conn.fetchval(sql, *args))

    def fails(self, sql: str, *args) -> str:
        """The error a statement is refused with (inside a savepoint when in
        a transaction, so the test's transaction goes on)."""
        inside = self.conn.is_in_transaction()
        if inside:
            self.exec("savepoint refused")
        try:
            self.exec(sql, *args)
        except asyncpg.PostgresError as e:
            if inside:
                self.exec("rollback to savepoint refused")
            return f"{e.message}\n{getattr(e, 'hint', '') or ''}"
        if inside:
            self.exec("rollback to savepoint refused")
        raise AssertionError(f"not refused: {sql}")

    def as_seed(self) -> None:
        self.exec("select set_config('app.pieces_seed', 'on', true)")

    def as_hand(self) -> None:
        self.exec("select set_config('app.pieces_seed', '', true), "
                  "set_config('app.pieces_check', '', true)")

    def as_check(self) -> None:
        self.exec("select set_config('app.pieces_check', 'on', true)")

    def close(self) -> None:
        self.run(self.conn.close())
        self.loop.close()


@pytest.fixture
def raw_db():
    """A connection outside any transaction (the migration tests)."""
    if not local_database_is_up():
        pytest.skip("the local Supabase database isn't running: supabase db start")
    db = Db()
    yield db
    db.close()


@pytest.fixture
def db(raw_db: Db):
    """The local database with the piece catalog, inside a transaction that
    is rolled back."""
    if raw_db.val("select to_regclass('public.pieces')") is None:
        pytest.skip("the local database has no piece catalog yet: supabase db reset")
    raw_db.exec("begin")
    yield raw_db
    raw_db.exec("rollback")


# The unit tests' guards against the hosted database (tests/conftest.py)
# refuse to build the SQL repositories; here they are built on purpose,
# against the local database only.
@pytest.fixture(autouse=True)
def _no_hosted_topics():
    return None


@pytest.fixture(autouse=True)
def _no_hosted_notebook():
    return None


@pytest.fixture(autouse=True)
def _no_hosted_course_state():
    return None


@pytest.fixture
def local_sessions(raw_db):
    """A SQLAlchemy sessionmaker on the local database (no pool: the test
    client runs the app on a loop of its own). What is written through it is
    committed: a test that writes cleans up after itself."""
    if raw_db.val("select to_regclass('public.pieces')") is None:
        pytest.skip("the local database has no piece catalog yet: supabase db reset")
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(LOCAL_ASYNC, poolclass=NullPool)
    return async_sessionmaker(engine.execution_options(isolation_level="READ COMMITTED"),
                              expire_on_commit=False)


@pytest.fixture
def sql_client(client, local_sessions):
    """The app with the topics' real repository on the local database;
    everything else in memory, as in the unit tests."""
    from app.main import app
    from app.topics.repository import SqlTopicRepository, get_topic_repo

    from app.grammar.cards import SqlGrammarRepository, get_grammar_repo

    repo = SqlTopicRepository(local_sessions)
    cards = SqlGrammarRepository(local_sessions)
    app.dependency_overrides[get_topic_repo] = lambda: repo
    app.dependency_overrides[get_grammar_repo] = lambda: cards
    return client


@pytest.fixture(autouse=True)
def _no_hosted_grammar():
    return None
