"""What the app of 2027-01-01 (main d66cde7, build 16) gets, byte for byte.

It draws every piece and follows the grammar path, but it doesn't say that it knows a
course after A2. So nothing of B1's course may reach it: not with the switch off, and not
with it on and a unit live ("B1 is there" below). The fingerprints were taken on main
c40d8e3, before the first line for B1 was written. They change only when content itself is
published or edited, or an answer changes on purpose: then take them again, and say why in
the commit:

    FREEZE=1 uv run pytest tests/test_app_of_build_16.py
"""

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from app.core.config import get_settings
from app.learners.schemas import CefrLevel, Learner
from app.live.relay import session_start
from app.main import app
from app.topics.content import topics as authored
from tests.b1_unit import with_b1
from tests.conftest import bearer, make_token, settings

PRINTS = Path(__file__).parent / "snapshots" / "app_2027_01_01.json"
APP = {"X-Pieces": (
    "argue@1,article@1,build@1,choice@1,dialogue@1,expressions@1,gap@1,grammar.change@1,"
    "grammar.endings@1,grammar.example@1,grammar.place@1,grammar.scene@1,grammar.sort@1,"
    "grammar@1,grammar_path@1,hear_build@1,hear_pick@1,hear_word@1,listen@1,match@1,"
    "reading@1,words@1")}
CAN = "appointments,chat,facts,help,invitation,letters,level"
LEARNER = UUID("00000000-0000-4000-8000-000000000016")
T0 = datetime(2026, 12, 1, 9, tzinfo=UTC)
NOW = datetime(2027, 1, 1, 10, tzinfo=UTC)
LEVELS = [level.value for level in CefrLevel]
ROUTES = [f"/v1/bootstrap?can={CAN}", "/v1/content/manifest", "/v1/content/topics",
          "/v1/content/topics?v=2", "/v1/content/topics?v=3", "/v1/content/grammar",
          "/v1/content/grammar?v=2", "/v1/content/path", "/v1/topics", "/v1/topics/wohnung",
          "/v1/topics/homeoffice", "/v1/me", "/v1/me/topics", "/v1/me/course",
          "/v1/notebook/practice"]


def _learner(level: str) -> Learner:
    return Learner(id=LEARNER, display_name="Mia", level=CefrLevel(level))


def _same(name: str, body: bytes) -> None:
    prints = json.loads(PRINTS.read_text()) if PRINTS.exists() else {}
    now = hashlib.sha256(body).hexdigest()[:16]
    if os.environ.get("FREEZE"):  # (together with "B1 is there" taken off `course`)
        PRINTS.write_text(json.dumps(prints | {name: now}, indent=1, sort_keys=True) + "\n")
        return
    assert prints[name] == now, f"{name} is no longer what it was on 2027-01-01"


@pytest.fixture(params=LEVELS)
def level(request, learners, notebook) -> str:
    learners.rows[LEARNER] = _learner(request.param)
    ex = ({"said": "ein Hund", "correct": "einen Hund", "session_id": "x",
           "at": T0.isoformat()},)
    notebook.add_mistake(LEARNER, "case.accusative", T0, occurrences=3, examples=ex)
    notebook.add_mistake(LEARNER, "gender.noun", T0, status="improving", clean_sessions=1,
                         correct_uses=2)
    notebook.add_mistake(LEARNER, "relative.pronoun", T0, occurrences=2, examples=ex)
    notebook.add_mistake(LEARNER, "mood.konjunktiv", T0 - timedelta(days=5),
                         status="resolved", clean_sessions=3, correct_uses=4)
    notebook.add_mistake(LEARNER, "plural.noun", T0 - timedelta(days=9), status="resolved",
                         clean_sessions=3, correct_uses=3)
    return request.param


@pytest.fixture(params=["as it was", "B1 is there"])
def course(request, client, topics, grammar_cards, monkeypatch) -> None:
    """The second time with a unit of B1 live, its rule's card and its step, and the
    course of B1 on for everyone."""
    if request.param == "B1 is there":
        with_b1(topics, grammar_cards, monkeypatch)
        app.dependency_overrides[get_settings] = lambda: settings(
            live_voices="cedar,marin", course_levels="A0,A1,A2,B1")


@pytest.mark.parametrize("route", ROUTES)
def test_the_app_of_build_16_gets_the_same_bytes(client, level, route, course):
    r = client.get(route, headers=bearer(make_token(LEARNER)) | APP)
    assert r.status_code == 200, r.text
    body = r.content
    if route.startswith("/v1/bootstrap"):  # without the week's allowance, which has a time
        body = json.dumps({k: v for k, v in r.json().items() if k != "allowance"}).encode()
    _same(f"{level} {route}", body)


@pytest.mark.parametrize("levels", ["A0,A1,A2", "A0,A1,A2,B1"])
@pytest.mark.parametrize("what", ["talk", "topic", "mission"])
@pytest.mark.parametrize("level", LEVELS)
def test_a_call_starts_as_it_did(monkeypatch, level, what, levels):
    """The tutor's whole instructions, for every level: a free talk, one about a topic,
    and the role play of an A2 unit."""
    from app.tutor import persona

    class Then(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(persona, "datetime", Then)
    by_id = {t.id: t for t in authored()}
    start = session_start(
        settings(brain_enabled=True, course_levels=levels), _learner(level),
        topic={"talk": None, "topic": by_id["homeoffice"], "mission": by_id["wohnung"]}[what],
        mission=what == "mission")
    _same(f"{level} call: {what}", json.dumps(start, sort_keys=True).encode())
