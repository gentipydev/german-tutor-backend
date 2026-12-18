"""Versioned content (app/content/, routes in app/api/routes/content.py): the
manifest, the topics as the app keeps them, the version as their hash and
ETag, the cache, and the app's test fixture kept equal to the repo's content."""

import asyncio
import json
from pathlib import Path

import pytest

from app.content.topics import (
    FORMATS_V2,
    ContentCache,
    body_of,
    course_body_of,
    served,
    served_course,
    version_of,
)
from app.topics.content import topics
from tests.conftest import bearer

APP_FIXTURE = (Path(__file__).resolve().parents[2]
               / "german-tutor-mobile" / "test" / "topics" / "topics.json")


def test_the_manifest_names_each_set_and_its_version(client):
    r = client.get("/v1/content/manifest", headers=bearer())
    assert r.status_code == 200, r.text
    # (With the course, a third set: everything, for the apps that know it;
    # and since its phase 4 the grammar cards, tests/test_grammar.py.)
    from app.grammar.cards import grammar
    assert r.json() == {"sets": {"topics": version_of(served(topics())),
                                 "topics.v2": version_of(served(topics(), FORMATS_V2)),
                                 "topics.v3": version_of(served_course(topics())),
                                 "grammar": grammar().version}}


def test_the_topics_come_whole_with_their_version_as_etag(client):
    r = client.get("/v1/content/topics", headers=bearer())
    assert r.status_code == 200, r.text
    body = r.json()
    assert [t["id"] for t in body["topics"]] == [
        t.id for t in topics() if t.format == "training"]
    first = body["topics"][0]
    assert first["step_count"] == len(first["steps"]) == 5 and first["questions"] == 7
    # Nothing of the learner's: that comes with GET /v1/me/topics.
    assert not {"help", "saved", "progress"} & first.keys()
    assert r.headers["etag"] == f'"{body["version"]}"'
    assert r.headers["cache-control"] == "private, max-age=3600"
    assert client.get("/v1/content/topics", headers=bearer() | {
        "If-None-Match": r.headers["etag"]}).status_code == 304


def test_the_version_is_the_hash_of_what_is_served(client):
    body = client.get("/v1/content/topics", headers=bearer()).json()
    from app.content.topics import ContentTopic
    assert body["version"] == version_of([ContentTopic.model_validate(t)
                                          for t in body["topics"]])
    assert len(body["version"]) == 16


def test_the_version_changes_with_the_content_and_only_then():
    same = version_of(served(topics()))
    assert version_of(served(topics())) == same
    changed = list(topics())
    changed[0] = changed[0].model_copy(update={"title_de": "Beim Bäcker!"})
    assert version_of(served(changed)) != same
    assert version_of(served(list(reversed(topics())))) != same  # order is content too


def test_content_needs_a_sign_in_but_no_learner(client, learners):
    assert client.get("/v1/content/manifest").status_code == 401
    assert client.get("/v1/content/topics").status_code == 401
    client.get("/v1/content/topics", headers=bearer())
    assert learners.rows == {}  # nobody was looked up or created


def test_the_cache_reads_the_content_once_per_ttl():
    now = [0.0]
    cache = ContentCache(ttl=300, clock=lambda: now[0])
    reads = []

    async def load():
        reads.append(1)
        return list(topics())

    async def run():
        a = await cache.topics(load)
        b = await cache.topics(load)
        now[0] = 299
        c = await cache.topics(load)
        now[0] = 301
        d = await cache.topics(load)
        return a, b, c, d

    a, b, c, d = asyncio.run(run())
    assert len(reads) == 2
    assert a is b is c and d is not a and d.version == a.version


def test_one_read_for_many_at_once():
    cache = ContentCache()
    reads = []

    async def load():
        reads.append(1)
        await asyncio.sleep(0.01)
        return list(topics())

    async def run():
        return await asyncio.gather(*(cache.topics(load) for _ in range(5)))

    snapshots = asyncio.run(run())
    assert len(reads) == 1 and len({id(s) for s in snapshots}) == 1


def test_the_routes_read_the_content_from_the_cache(client, topics):
    h = bearer()
    for _ in range(3):
        client.get("/v1/content/topics", headers=h)
        client.get("/v1/content/manifest", headers=h)
        client.get("/v1/me/topics", headers=h)
    assert topics.content_reads == 1


@pytest.mark.skipif(not APP_FIXTURE.exists(), reason="the app's checkout isn't beside this one")
def test_the_apps_test_topics_are_this_content():
    """The app's tests answer as this backend: their fixture is the content
    route's body for the repo's content (scripts/pieces.py app-data writes it)."""
    on_disk = json.loads(APP_FIXTURE.read_text(encoding="utf-8"))
    # (The app reads the course's set now, `topics.v3`.)
    assert on_disk == course_body_of(topics()).model_dump(mode="json")
