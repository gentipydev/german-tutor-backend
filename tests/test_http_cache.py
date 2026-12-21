"""Conditional GETs (app/core/http_cache.py): every JSON answer to a GET under
/v1 has an ETag and a Cache-Control, a matching If-None-Match gets 304 and no
body, and every answer under /v1 says how long the server took."""

import re

import pytest

from app.core.http_cache import etag_of, matches
from tests.conftest import bearer

GETS = ["/v1/me", "/v1/bootstrap", "/v1/notebook", "/v1/notebook/words",
        "/v1/notebook/practice", "/v1/notebook/conversations", "/v1/topics",
        "/v1/topics/baecker", "/v1/me/topics", "/v1/content/manifest",
        "/v1/content/topics"]


@pytest.mark.parametrize("path", GETS)
def test_every_get_has_an_etag_and_answers_304_when_it_matches(client, path):
    h = bearer()
    first = client.get(path, headers=h)
    assert first.status_code == 200, first.text
    etag = first.headers["etag"]
    assert re.fullmatch(r'"[0-9a-f]{16,32}"', etag)
    assert first.headers["cache-control"].startswith("private")
    again = client.get(path, headers=h | {"If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    assert again.headers["etag"] == etag
    assert again.headers["cache-control"] == first.headers["cache-control"]


def test_a_changed_answer_has_a_new_etag(client):
    h = bearer()
    old = client.get("/v1/me", headers=h).headers["etag"]
    client.patch("/v1/me", headers=h, json={"preferences": {"speaking_pace": "slow"}})
    r = client.get("/v1/me", headers=h | {"If-None-Match": old})
    assert r.status_code == 200
    assert r.headers["etag"] != old
    assert r.json()["preferences"]["speaking_pace"] == "slow"


def test_learner_data_is_private_and_asked_again(client):
    r = client.get("/v1/notebook", headers=bearer())
    assert r.headers["cache-control"] == "private, no-cache"


def test_a_weak_or_listed_tag_matches_and_star_too(client):
    h = bearer()
    etag = client.get("/v1/me", headers=h).headers["etag"]
    for asked in (f"W/{etag}", f'"other", {etag}', "*"):
        assert client.get("/v1/me", headers=h | {"If-None-Match": asked}).status_code == 304


def test_another_tag_gets_the_whole_answer(client):
    h = bearer()
    r = client.get("/v1/me", headers=h | {"If-None-Match": '"0000"'})
    assert r.status_code == 200 and r.json()["id"]


def test_errors_and_writes_carry_no_etag(client):
    assert "etag" not in client.get("/v1/me").headers  # 401
    assert "etag" not in client.get("/v1/topics/nope", headers=bearer()).headers  # 404
    r = client.patch("/v1/me", headers=bearer(), json={"preferences": {"address": "sie"}})
    assert r.status_code == 200 and "etag" not in r.headers


def test_every_answer_says_how_long_the_server_took(client):
    for r in (client.get("/v1/me", headers=bearer()),
              client.patch("/v1/me", headers=bearer(), json={"display_name": "Mia"}),
              client.get("/v1/me")):
        timing = r.headers["server-timing"]
        assert re.fullmatch(r'app;dur=[0-9.]+, db;dur=[0-9.]+;desc="\d+ statements"', timing)


def test_health_is_left_alone(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert "etag" not in r.headers and "server-timing" not in r.headers


def test_matching_rules():
    tag = etag_of(b"{}")
    assert matches(tag, tag)
    assert matches(b"W/" + tag, tag)
    assert matches(b'"a", ' + tag, tag)
    assert matches(b"*", tag)
    assert not matches(b'"a"', tag)
    assert not matches(b"", tag)


def test_a_big_answer_is_compressed_and_keeps_its_etag(client):
    path, h = "/v1/content/grammar", bearer()
    plain = client.get(path, headers=h | {"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    small = client.get(path, headers=h | {"Accept-Encoding": "gzip"})
    assert small.headers["content-encoding"] == "gzip"
    assert int(small.headers["content-length"]) < len(plain.content) / 3
    # (The client unpacks it.)
    assert small.content == plain.content
    assert small.headers["etag"] == plain.headers["etag"]
    assert "accept-encoding" in small.headers["vary"].lower()
    # What it knows by its ETag still costs nothing.
    again = client.get(path, headers=h | {"Accept-Encoding": "gzip",
                                          "If-None-Match": small.headers["etag"]})
    assert again.status_code == 304 and again.content == b""
    # A short answer isn't worth it.
    manifest = client.get("/v1/content/manifest", headers=h | {"Accept-Encoding": "gzip"})
    assert "content-encoding" not in manifest.headers
