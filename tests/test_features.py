"""The switches of the newer features (app/core/features.py), what the app is told of
them, and the places they are built into."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.deps import current_learner, only_if_on
from app.core.config import get_settings
from app.core.features import is_on
from app.learners.schemas import CefrLevel, History, Learner
from app.live.extras import get_extras
from app.main import app
from app.numbers.events import note
from app.tutor.persona import written_for
from app.tutor.registry import TUTORS, TutorId, tutor_of_prompt
from tests.conftest import bearer, make_token, settings

EMMA = TUTORS[TutorId.EMMA]
MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2)


@pytest.mark.parametrize("on, expected", [
    ({}, False),
    ({"features": "chat, exam"}, True),
    ({"features_early": "chat"}, False),
    ({"features_early": "chat", "admin_user_ids": str(MIA.id)}, True),
    ({"features_early": "exam", "admin_user_ids": str(MIA.id)}, False),
])
def test_a_switch_for_everyone_or_first_for_a_few(on, expected):
    assert is_on("chat", settings(**on), MIA) is expected


def test_the_app_is_told_what_it_may_show(client):
    sub = uuid4()
    app.dependency_overrides[get_settings] = lambda: settings(
        features="chat", features_early="exam", admin_user_ids=str(sub))

    def told(query: str, who) -> list[str] | None:
        return client.get(f"/v1/bootstrap{query}",
                          headers=bearer(make_token(who))).json().get("features")

    assert told("?can=exam,chat,flying", sub) == ["chat", "exam"]
    assert told("?can=exam,chat", uuid4()) == ["chat"]
    assert told("?can=exam", uuid4()) == []
    assert told("", sub) is None  # an app from before gets the answer it always got


def test_its_routes_are_there_only_while_it_is_on():
    small, router = FastAPI(), APIRouter(dependencies=[Depends(only_if_on("chat"))])
    router.get("/chat")(lambda: "here")
    small.include_router(router)
    small.dependency_overrides[current_learner] = lambda: MIA
    for on, answer in ({}, 404), ({"features": "chat"}, 200):
        small.dependency_overrides[get_settings] = lambda on=on: settings(**on)
        assert TestClient(small).get("/chat").status_code == answer


def test_every_name_is_one_features_alone():
    names = [extra.name for extra in get_extras()]
    assert len(names) == len(set(names))


def test_the_prompt_for_writing_says_whose_it_is_and_nothing_of_listening():
    text = written_for(MIA, "You write with them today.\n", History(sessions=2),
                       tutor=EMMA, now=datetime(2026, 12, 23, tzinfo=UTC))
    assert tutor_of_prompt(text) is EMMA
    assert "Mia" in text and text.endswith("You write with them today.\n")
    assert "Interruption policy" not in text and "elegat" not in text


def test_a_number_is_noted_and_nothing_can_go_wrong():
    assert note(MIA.id, "recap.opened", seconds=3) is None
