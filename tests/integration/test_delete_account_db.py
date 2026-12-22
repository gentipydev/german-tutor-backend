"""Deleting an account on a real database: everything of theirs goes, and
nothing of anyone else's."""

import asyncio
from uuid import UUID, uuid4

import pytest

from app.core.security import AuthUser
from app.learners.repository import _DELETE_ACCOUNT, SqlLearnerRepository
from tests.integration.shape import fill, learner_id


def counts(db, who: UUID) -> dict[str, int]:
    """How many rows each table has of theirs, the sign-in's own too."""
    of = {f"{t['t']}": f"select count(*) from {t['t']} where {t['c']} = $1" for t in db.rows(
        "select k.conrelid::regclass::text as t, a.attname as c from pg_constraint k "
        "join pg_attribute a on a.attrelid = k.conrelid and a.attnum = k.conkey[1] "
        "where k.contype = 'f' and k.confdeltype = 'c' "
        "and k.confrelid in ('public.learners'::regclass, 'auth.users'::regclass)")}
    of["auth.users"] = "select count(*) from auth.users where id = $1"
    of["session_turns"] = ("select count(*) from public.session_turns t join "
                           "public.tutor_sessions s on s.id = t.session_id "
                           "where s.learner_id = $1")
    return {table: db.val(sql, who) for table, sql in of.items()}


def test_everything_of_theirs_goes_and_nothing_else(db):
    mia, ben = learner_id(1), learner_id(2)
    for who in (mia, ben):  # left by the migration tests, perhaps
        db.exec("delete from auth.users where id = $1", who)
    fill(db, learners=2)
    provider = "insert into auth.identities (provider_id, user_id, identity_data, provider) " \
               "values ($2, $1, '{}', 'google')"
    for who in (mia, ben):
        db.exec(provider, who, str(who))
        db.exec("insert into auth.sessions (id, user_id) values ($1, $2)", uuid4(), who)
    before, others = counts(db, mia), counts(db, ben)
    ours = {t for t, n in before.items() if n and not t.startswith("auth.")}
    assert len(ours) >= 8, before  # the check would be empty without rows
    turns = db.val("select count(*) from public.session_turns")
    db.exec(str(_DELETE_ACCOUNT).replace(":id", "$1"), mia)
    assert set(counts(db, mia).values()) == {0}, counts(db, mia)
    assert counts(db, ben) == others
    assert db.val("select count(*) from public.session_turns") == turns - before["session_turns"]


def test_the_repository_deletes_and_nobody_comes_back(raw_db, local_sessions):
    who = AuthUser(id=uuid4(), email="mia@example.com", full_name="Mia")
    repo = SqlLearnerRepository(local_sessions)
    raw_db.exec("insert into auth.users (id) values ($1)", who.id)

    async def scenario() -> None:
        assert (await repo.get_or_create(who)).id == who.id
        await repo.delete(who.id)
        await repo.delete(who.id)  # asked again
        with pytest.raises(PermissionError):
            await repo.get_or_create(who)

    asyncio.run(scenario())
    assert set(counts(raw_db, who.id).values()) == {0}
