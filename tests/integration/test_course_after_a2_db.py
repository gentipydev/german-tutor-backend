"""The made-up unit of B1 (tests/b1_unit.py) through a real database: written as a seed
writes a unit, its practice as a delivery brings it, and served to the app that knows the
course and to the one that doesn't. These tests commit; they put back what they changed."""

import json

import pytest

from app.core.config import get_settings
from app.main import app
from app.pieces import seed
from app.pieces.catalog import catalog
from app.pieces.content import repo_cards, repo_topics
from app.pieces.snapshot import Snapshot
from tests import b1_unit
from tests.b1_unit import RULE, UNIT
from tests.conftest import bearer, make_token, settings
from tests.integration.test_serving_sql import NOBODY
from tests.test_app_of_build_16 import APP

NEW = {"X-Pieces": f"{APP['X-Pieces']},course_b1@1"}
ON = settings(live_voices="cedar,marin", course_levels="A0,A1,A2,B1")
WHO = bearer(make_token(NOBODY))


@pytest.fixture
def b1(sql_client, raw_db):
    """The unit, its card and its practice live in the local database."""
    if "'B1'" not in (raw_db.val("select pg_get_viewdef('public.grammar_practice_live')") or ""):
        pytest.skip("the local database doesn't have the course's migration yet")
    found = seed.changes([b1_unit.unit()], Snapshot(), [b1_unit.card()])
    raw_db.exec(seed.sql(found))
    for piece in b1_unit.practice():
        raw_db.exec(
            "insert into public.pieces (id, type, v, data, level, tags, pattern_key, lemmas, "
            "status, owner, origin, licence) values ($1, $2, 1, $3, 'B1', $4, $5, '{}', "
            "'draft', 'import', 'authored', 'own-work')", piece["id"], piece["type"],
            json.dumps(piece["data"]), piece["tags"], RULE)
    checked(raw_db)
    raw_db.exec("update public.pieces set status = 'published' where id like 'probe.%'")
    app.dependency_overrides[get_settings] = lambda: ON
    yield sql_client
    raw_db.exec("delete from public.topics where id = $1", UNIT)
    raw_db.exec("delete from public.grammar_cards where pattern_key = $1", RULE)
    raw_db.exec("delete from public.pieces where id like 'probe%' or id like $1",
                f"grammar.{RULE}.%")
    # (The real card of that rule, where there is one, as its migration wrote it.)
    if real := [c for c in repo_cards() if c.pattern_key == RULE]:
        raw_db.exec(seed.sql(seed.changes([], Snapshot(), real)))


def checked(db) -> None:
    """What the backend's own round does with new drafts: check them, and write it down."""
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.pieces import tools
    from app.pieces.service import checker_for
    from app.pieces.store import SqlPieceStore
    from tests.integration.conftest import LOCAL_ASYNC

    async def work():
        store = SqlPieceStore(async_sessionmaker(
            create_async_engine(LOCAL_ASYNC, poolclass=NullPool)
            .execution_options(isolation_level="READ COMMITTED"), expire_on_commit=False))
        return await tools.check(store, await checker_for(settings(), store),
                                 ids=[p["id"] for p in b1_unit.practice()])

    said = asyncio.run(work())
    assert "(0 with errors)" in said[0], said


def body(client, path: str, header=NEW) -> dict:
    r = client.get(path, headers=WHO | header)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_unit_comes_out_as_it_went_in(b1, raw_db):
    """Every check of the database let it through: it is live, whole, with its practice."""
    assert raw_db.val("select count(*) from public.topics_live where id = $1", UNIT) == 1
    assert raw_db.val("select count(*) from public.grammar_practice_live "
                      "where pattern_key = $1 and level = 'B1'", RULE) == 14
    mine = json.loads(b1_unit.for_the_app())
    unit = body(b1, "/v1/content/topics?v=3")["topics"][-1]

    def plain(value):  # (a `rev` counts the writes)
        if isinstance(value, dict):
            return {k: plain(v) for k, v in value.items() if k != "rev"}
        return [plain(v) for v in value] if isinstance(value, list) else value

    assert plain(unit) == plain(mine["topics"][0])
    card = body(b1, "/v1/content/grammar?v=2")["cards"][-1]
    assert card["key"] == RULE and card["level"] == "B1" and len(card["practice"]) == 14
    assert plain(card) | {"practice": None} == plain(mine["cards"][0]) | {"practice": None}


def test_the_app_from_before_never_sees_it(b1):
    for path in ("/v1/content/topics", "/v1/content/topics?v=2", "/v1/content/topics?v=3"):
        assert [t["id"] for t in body(b1, path, APP)["topics"]] == [
            t.id for t in repo_topics()
            if (t.fields["level"] <= "A2" if t.fields.get("course")
                else path.endswith(("2", "3")))]
    cards = body(b1, "/v1/content/grammar?v=2", APP)["cards"]
    assert [c["key"] for c in cards] == [
        c.pattern_key for c in repo_cards() if c.pattern_key not in b1_unit.real_rules()]
    assert not any(p["level"] == "B1" for c in cards for p in c["practice"])


def test_the_catalogs_levels_are_in_the_database(raw_db):
    """The migration holds what catalog/ says: a unit's numbers, and the levels a type is
    written for."""
    meta = json.loads(raw_db.val(
        "select meta from public.piece_types where type = 'topic' and v = 1"))
    if "unit_spec" not in meta:
        pytest.skip("the local database doesn't have the course's migration yet")
    assert meta["unit_spec"] == catalog().versions["topic", 1].meta["unit_spec"]
    for type_ in ("words", "dialogue", "gap", "grammar.scene"):
        levels = json.loads(raw_db.val(
            "select meta from public.piece_types where type = $1 and v = 1", type_))["levels"]
        assert {"A0", "A1", "A2", "B1"} <= set(levels)
