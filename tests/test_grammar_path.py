"""The content set `grammar.path`: what the new app needs to know of the
rules beyond their cards. Only an app that says it follows the path
(`grammar_path@1`) hears of it; today's app gets what it always got
(tests/test_todays_app.py)."""

import pytest

from app.content.topics import get_content_cache
from app.main import app
from app.pieces.content import repo_topics
from app.topics.repository import get_topic_repo
from tests.conftest import bearer
from tests.test_pieces_serving import ALL

NEW = {"X-Pieces": f"{ALL},grammar_path@1"}
OLD = {"X-Pieces": ALL}
PATH = "/v1/content/path"


@pytest.fixture
def live(client, topics):
    """The topics as the database gives them: each step knows its piece and
    the rule it tests."""
    async def content():
        return [t.live() for t in repo_topics()]

    topics.content = content
    app.dependency_overrides[get_topic_repo] = lambda: topics
    return client


def test_each_unit_exercise_names_its_rule(live):
    body = live.get(PATH, headers=bearer() | NEW).json()
    wanted = {p.id: p.pattern_key for t in repo_topics() if t.fields["level"] <= "A2"
              for p in t.pieces if p.pattern_key is not None and p.type != "grammar"}
    assert body["exercises"] == wanted and len(wanted) == 116
    assert body["exercises"]["hallo.gap.1"] == "conjugation.ending"
    assert body["exercises"]["baecker.article.1"] == "gender.noun"
    # Not what asks for a word, what is heard, or the unit's card itself.
    for other in ("telefon.gap.2", "hallo.hear_pick.1", "baecker.grammar.1"):
        assert other not in body["exercises"]


def test_the_rules_come_in_the_order_they_are_learnt(live):
    from app.grammar.path import repo_path

    body = live.get(PATH, headers=bearer() | NEW).json()
    assert [s["pattern"] for s in body["steps"]] == [
        s.pattern for s in repo_path() if s.level.value <= "A2"]
    assert set(body) == {"version", "steps", "exercises"}


def test_a_rule_whose_card_isnt_live_is_not_on_it(live, grammar_cards):
    """A draft, or a card taken off the air: no app hears of it."""
    grammar_cards.live = [c for c in grammar_cards.live if c.card.key != "gender.noun"]
    steps = live.get(PATH, headers=bearer() | NEW).json()["steps"]
    assert "gender.noun" not in {s["pattern"] for s in steps}
    assert all("gender.noun" not in s["needs"] for s in steps) and len(steps) == 41


def test_the_manifest_and_the_start_up_call_name_it_to_an_app_that_follows_it(live):
    version = live.get(PATH, headers=bearer() | NEW).json()["version"]
    assert live.get("/v1/content/manifest", headers=bearer() | NEW).json()["sets"][
        "grammar.path"] == version
    assert live.get("/v1/bootstrap", headers=bearer() | NEW).json()["content"][
        "grammar.path"] == version
    for header in ({}, OLD):
        assert "grammar.path" not in live.get(
            "/v1/content/manifest", headers=bearer() | header).json()["sets"]
        assert "grammar.path" not in live.get(
            "/v1/bootstrap", headers=bearer() | header).json()["content"]


def test_the_other_sets_are_the_same_for_both(live):
    """The new app downloads nothing again because of the path."""
    old = live.get("/v1/content/manifest", headers=bearer() | OLD).json()["sets"]
    new = live.get("/v1/content/manifest", headers=bearer() | NEW).json()["sets"]
    assert {k: v for k, v in new.items() if k != "grammar.path"} == old


def test_it_is_fetched_once(live):
    r = live.get(PATH, headers=bearer() | NEW)
    assert r.headers["etag"] == f'"{r.json()["version"]}"'
    assert "max-age" in r.headers["cache-control"]
    again = live.get(PATH, headers=bearer() | NEW | {"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304 and again.content == b""
    assert len(r.content) < 12_000  # a few kilobytes, once


def test_it_needs_a_token(client):
    assert client.get(PATH).status_code == 401


def test_a_content_cache_is_shared(live, content_cache, topics):
    """The path is made of what is kept already: no read of its own."""
    reads = []
    inner = topics.content

    async def counted():
        reads.append(1)
        return await inner()

    topics.content = counted
    app.dependency_overrides[get_content_cache] = lambda: content_cache
    for route in ("/v1/content/topics?v=3", PATH, "/v1/content/manifest", PATH):
        assert live.get(route, headers=bearer() | NEW).status_code == 200
    assert len(reads) == 1
