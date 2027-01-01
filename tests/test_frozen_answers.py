"""What the app of 2026-12-18 (main 53fc446) gets, byte for byte.

The piece catalog moved the content from `topic_steps` and
app/grammar/content.json into pieces. An app that sends no `X-Pieces` must
not notice: the four content sets, the manifest and the topic routes answer
with exactly the bytes they answered with before the move. Those bytes were
written once, from main 852de83, into tests/snapshots/frozen_2026_12_18/.

They change only when the content itself changes (a topic's text, a new
topic): then write them again, and say why in the commit:

    FREEZE=1 uv run pytest tests/test_frozen_answers.py
"""

import os
from pathlib import Path
from uuid import UUID

import pytest

from app.topics.content import topics
from tests.conftest import bearer, make_token

FROZEN = Path(__file__).parent / "snapshots" / "frozen_2026_12_18"
LEARNER = UUID("00000000-0000-4000-8000-000000000001")

ROUTES = {
    "content_topics": "/v1/content/topics",
    "content_topics_v2": "/v1/content/topics?v=2",
    "content_topics_v3": "/v1/content/topics?v=3",
    "content_grammar": "/v1/content/grammar",
    "content_manifest": "/v1/content/manifest",
    "topics_list": "/v1/topics",
    "me_topics": "/v1/me/topics",
} | {f"topic_{t.id}": f"/v1/topics/{t.id}" for t in topics()
     # (A unit after A2 isn't there for it: tests/test_course_after_a2.py.)
     if t.course is None or t.level.value <= "A2"}


@pytest.mark.parametrize("name", ROUTES)
def test_an_app_without_x_pieces_gets_the_same_bytes(client, name):
    r = client.get(ROUTES[name], headers=bearer(make_token(LEARNER)))
    assert r.status_code == 200, r.text
    path = FROZEN / f"{name}.json"
    if os.environ.get("FREEZE"):
        path.write_bytes(r.content)
    assert r.content == path.read_bytes(), f"{ROUTES[name]} no longer answers as frozen"
    if name.startswith("content_") and name != "content_manifest":
        assert r.headers["etag"] == f'"{r.json()["version"]}"'


def test_nothing_frozen_is_left_over():
    assert {p.stem for p in FROZEN.glob("*.json")} == set(ROUTES)
