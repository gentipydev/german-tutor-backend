"""The switches of the newer features (app/core/features.py), what the app is told of
them, and the places they are built into."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from app import main as server
from app.api.deps import only_if_on
from app.api.routes import appointments, chat, exam, facts, letters, level, shop
from app.core.config import get_settings
from app.core.features import is_on
from app.learners.schemas import CefrLevel, History, Learner
from app.live.extras import Extra, get_extras
from app.main import app
from app.numbers.events import note
from app.tutor.persona import written_for
from app.tutor.registry import TUTORS, TutorId, tutor_of_prompt
from tests.conftest import bearer, make_token, settings

EMMA = TUTORS[TutorId.EMMA]
MIA = Learner(id=uuid4(), display_name="Mia", level=CefrLevel.A2)


@pytest.mark.parametrize("given, expected", [
    ({}, True),
    ({"features": "chat, help"}, True),
    ({"features": "help"}, False),
    ({"features": ""}, False),
])
def test_a_feature_is_on_unless_it_was_taken_back(given, expected):
    assert is_on("chat", settings(**given)) is expected


def test_whatever_is_built_is_on():
    """Built is what adds something to a conversation or has a route (`exam` and `shop`
    are empty places). One that has to stay off until it is finished is named here."""
    unfinished: set[str] = set()
    hooks = {name for name, hook in vars(Extra).items() if name[0] != "_" and callable(hook)}
    built = {e.name for e in get_extras() if hooks & {*vars(type(e))}}
    built |= {place.router.tags[0]
              for place in (appointments, chat, exam, facts, letters, level, shop)
              if place.router.routes}
    assert {"chat", "facts", "help"} <= built and "exam" not in built
    assert built - unfinished <= {*settings().features}


def test_every_learner_is_told_the_same(client):
    """Also somebody of ADMIN_USER_IDS: their calls are watched, and that is all."""
    admin = uuid4()

    def told(query: str, **given) -> list[str] | None:
        app.dependency_overrides[get_settings] = lambda: settings(
            admin_user_ids=str(admin), **given)
        theirs, others = (client.get(f"/v1/bootstrap{query}", headers=bearer(make_token(who)))
                          .json().get("features") for who in (admin, uuid4()))
        assert theirs == others
        return others

    ours = ["appointments", "chat", "facts", "help", "invitation", "letters"]  # the app's
    assert told(f"?can={','.join(ours)},flying") == ours
    assert told("?can=exam,shop,week") == []  # not built yet
    assert told("?can=chat,help", features="help") == ["help"]
    assert told("") is None  # an app from before gets the answer it always got


def test_its_routes_are_there_only_while_it_is_on():
    small, router = FastAPI(), APIRouter(dependencies=[Depends(only_if_on("chat"))])
    router.get("/chat")(lambda: "here")
    small.include_router(router)
    for given, answer in ({}, 200), ({"features": "help"}, 404):
        small.dependency_overrides[get_settings] = lambda given=given: settings(**given)
        assert TestClient(small).get("/chat").status_code == answer


@pytest.mark.parametrize("given, expected", [
    ({}, {"forget_expired_forever", "close_quiet_forever", "mark_left_behind_forever"}),
    ({"features": "appointments"}, {"forget_expired_forever"}),
    ({"features": "chat"}, {"close_quiet_forever"}),
    ({"features": "letters"}, {"mark_left_behind_forever"}),
    ({"features": "help"}, set()),
])
def test_the_server_does_their_work_from_its_start(client, monkeypatch, given, expected):
    """What goes on beside the routes: what has expired is forgotten, quiet conversations
    come to an end, and letters that a stopped server left behind are marked."""
    began = set()

    def job(name: str):
        async def runs(*_args, **_kwargs) -> None:
            began.add(name)
        return runs

    for name in "forget_expired_forever", "close_quiet_forever", "mark_left_behind_forever":
        monkeypatch.setattr(server, name, job(name))
    app.dependency_overrides[get_settings] = lambda: settings(pieces_check_seconds=0, **given)
    with client:
        assert client.get("/health").status_code == 200
    assert began == expected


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
