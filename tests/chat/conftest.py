"""The app with text talk on, its conversations in memory and a model that writes what
it is told."""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import UUID, uuid4

import pytest

from app.api.routes.chat import get_chat_model
from app.brain.analyzer import ExchangeAnalysis, MistakeOut
from app.chat.answers import Answers, get_answers
from app.chat.repository import InMemoryChats, get_chats
from app.core.config import get_settings
from app.learners.schemas import CefrLevel, Learner
from app.main import app
from tests.conftest import FakeTextModel, bearer, make_token, settings


class FakeWriter(FakeTextModel):
    """Writes the queued answers, each a list of pieces and what happens after the
    last; checks messages as FakeTextModel does (nothing found, unless told)."""

    def __init__(self) -> None:
        super().__init__()
        self.answers: list[tuple[list[str], Exception | None]] = []
        self.written: list[dict] = []
        self.wait: asyncio.Event | None = None

    def says(self, *pieces: str, error: Exception | None = None) -> "FakeWriter":
        self.answers.append((list(pieces), error))
        return self

    def finds(self, *mistakes: MistakeOut) -> "FakeWriter":
        return self.reply(ExchangeAnalysis(mistakes=list(mistakes), got_right=[], words=[],
                                           level="at", asr_doubt=False))

    async def parse(self, *args, **kwargs):
        if not self.replies:
            self.finds()
        return await super().parse(*args, **kwargs)

    async def write(self, **asked) -> AsyncIterator[str]:
        self.written.append(asked)
        pieces, error = self.answers.pop(0) if self.answers else (["Schön!"], None)
        if self.wait is not None:
            await self.wait.wait()
        for piece in pieces:
            yield piece
        if error is not None:
            raise error


def mistake(said="der Schlüssel", correct="den Schlüssel", key="case.accusative",
            **kw) -> MistakeOut:
    return MistakeOut(**{"said": said, "correct": correct, "pattern_key": key, "detail": None,
                         "confidence": 0.95, "tutor_corrected": False,
                         "blocks_meaning": False} | kw)


def events_of(response) -> list[tuple[str, dict]]:
    out = []
    for block in response.text.split("\n\n"):
        if block:
            name, data = block.split("\n")
            out.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


@dataclass
class Phone:
    """One learner's app."""

    client: object
    id: UUID
    headers: dict = field(default_factory=dict)

    def send(self, text: str, key: str | None = None, **more):
        return self.client.post("/v1/me/chat/messages", json={"text": text} | more, headers={
            **self.headers, "Idempotency-Key": key or f"key-{uuid4()}"})

    def told(self, text: str, key: str | None = None, **more) -> dict[str, dict]:
        """The events of a message, the last of each name."""
        r = self.send(text, key, **more)
        assert r.status_code == 200, r.text
        return dict(events_of(r))

    def page(self) -> dict:
        r = self.client.get("/v1/me/chat", headers=self.headers)
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
def model() -> FakeWriter:
    return FakeWriter()


@pytest.fixture
def chats(keys, memories) -> InMemoryChats:
    return InMemoryChats(keys=keys, findings=memories.findings)


@pytest.fixture
def chat_settings():
    return settings(features="chat", brain_enabled=True)


@pytest.fixture
def chat_client(client, chats, model, chat_settings):
    answers = Answers()
    app.dependency_overrides[get_settings] = lambda: chat_settings
    app.dependency_overrides[get_chats] = lambda: chats
    app.dependency_overrides[get_chat_model] = lambda: model
    app.dependency_overrides[get_answers] = lambda: answers
    return client


@pytest.fixture
def mia(chat_client, learners) -> Phone:
    return phone_of(chat_client, learners)


def phone_of(client, learners, **profile) -> Phone:
    who = uuid4()
    learners.rows[who] = Learner(**{"id": who, "display_name": "Mia",
                                    "level": CefrLevel.A2} | profile)
    return Phone(client, who, bearer(make_token(who)))
