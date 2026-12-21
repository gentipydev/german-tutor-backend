"""What the app of 2026-12-21 (main 1867272, build 7) gets, byte for byte.

It says what it draws in `X-Pieces`, but not that it follows the grammar
path, so nothing of the grammar loop may reach it: the content sets, the
start-up call, the topics, its course state and the notebook answer as they
did on main fb613d0. The fingerprints were taken there once. They change only
when content itself is published or edited: then take them again, and say why
in the commit:

    FREEZE=1 uv run pytest tests/test_todays_app.py
"""

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from app.learners.schemas import CefrLevel, Learner
from tests.conftest import bearer, make_token

PRINTS = Path(__file__).parent / "snapshots" / "todays_app_2026_12_21.json"
APP = {"X-Pieces": (
    "argue@1,article@1,build@1,choice@1,dialogue@1,expressions@1,gap@1,grammar.change@1,"
    "grammar.endings@1,grammar.example@1,grammar.scene@1,grammar.sort@1,grammar@1,"
    "hear_build@1,hear_pick@1,hear_word@1,listen@1,match@1,reading@1,words@1")}
LEARNER = UUID("00000000-0000-4000-8000-000000000021")
T0 = datetime(2026, 12, 1, 9, tzinfo=UTC)
ROUTES = ["/v1/content/manifest", "/v1/content/topics", "/v1/content/topics?v=2",
          "/v1/content/topics?v=3", "/v1/content/grammar", "/v1/content/grammar?v=2",
          "/v1/topics", "/v1/topics/baecker", "/v1/me/topics", "/v1/me/course",
          "/v1/notebook/practice", "/v1/bootstrap"]


@pytest.fixture(params=["A0", "A1", "A2", "B1"])
def level(request, learners, notebook) -> str:
    learners.rows[LEARNER] = Learner(id=LEARNER, display_name="Mia",
                                     level=CefrLevel(request.param))
    ex = ({"said": "ein Hund", "correct": "einen Hund", "session_id": "x",
           "at": T0.isoformat()},)
    notebook.add_mistake(LEARNER, "case.accusative", T0, occurrences=3, examples=ex)
    notebook.add_mistake(LEARNER, "gender.noun", T0, status="improving", clean_sessions=1,
                         correct_uses=2)
    notebook.add_mistake(LEARNER, "plural.noun", T0 - timedelta(days=9), status="resolved",
                         clean_sessions=3, correct_uses=3)
    return request.param


@pytest.mark.parametrize("route", ROUTES)
def test_todays_app_gets_the_same_bytes(client, level, route):
    r = client.get(route, headers=bearer(make_token(LEARNER)) | APP)
    assert r.status_code == 200, r.text
    body = r.content
    if route == "/v1/bootstrap":  # without the day's allowance, which has a time
        body = json.dumps({k: v for k, v in r.json().items() if k != "allowance"}).encode()
    prints = json.loads(PRINTS.read_text()) if PRINTS.exists() else {}
    name, now = f"{level} {route}", hashlib.sha256(body).hexdigest()[:16]
    if os.environ.get("FREEZE"):
        PRINTS.write_text(json.dumps(prints | {name: now}, indent=1, sort_keys=True) + "\n")
        return
    assert prints[name] == now, f"{name} no longer answers as on 2026-12-21"
