"""Test doubles: a signing key that stands in for the Supabase project's, an
in-memory learner store and a recorder that keeps everything in memory.
No test here touches the network or a database (see tests/integration)."""

import asyncio
import os
import time
from pathlib import Path
from uuid import UUID, uuid4

# Before anything of the app is imported: whatever a test builds by mistake
# (or a server it starts) reads these, never the real `.env`, whose database
# is the hosted one. The environment wins over the file (app/core/config.py).
os.environ.update(
    OPENAI_API_KEY="sk-test",
    SUPABASE_URL="https://test-ref.supabase.co",
    DATABASE_URL="postgresql://nobody:nothing@127.0.0.1:1/none",
    LIVE_ENDPOINT="ws://127.0.0.1:1/nowhere",
)

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.brain.repository import InMemoryMemories, get_memory_repo
from app.brain.review import get_review_spawner
from app.brain.session import get_brain_factory
from app.content.topics import ContentCache, get_content_cache
from app.core.config import Settings, get_settings
from app.grammar.cards import (
    GrammarCache,
    InMemoryGrammar,
    get_grammar_cache,
    get_grammar_repo,
)
from app.core.idempotency import InMemoryKeys
from app.core.security import TokenVerifier, get_verifier
from app.learners.repository import InMemoryLearners, get_learner_repo
from app.learners.schemas import Learner
from app.level_offer.talks import InMemoryLevelTalks, get_level_talks
from app.live.extras import get_extras
from app.main import app
from app.notebook import repository as notebook_repository
from app.course_state import repository as course_state_repository
from app.course_state.repository import InMemoryCourseState, get_course_state
from app.notebook.repository import InMemoryNotebook, get_notebook_repo
from app.sessions.allowance import InMemoryCallLog, get_call_log
from app.sessions.recorder import get_recorder_factory
from app.topics import repository as topic_repository
from app.topics.repository import InMemoryTopics, get_topic_repo

# The app's checkout, whose test fixtures a few tests compare with (they are
# skipped without it): the one beside this repo, or APP_REPO (a worktree).
APP_REPO = Path(os.environ.get("APP_REPO", "")
                or Path(__file__).resolve().parents[2] / "german-tutor-mobile")

SUPABASE_URL = "https://test-ref.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
KID = "test-key"
PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())


def settings(**kw) -> Settings:
    """Test settings; the real `.env` is never read."""
    return Settings(
        _env_file=None,
        openai_api_key="sk-test",
        supabase_url=SUPABASE_URL,
        database_url="postgresql://u:p@localhost:5432/test",
        **kw,
    )


class StaticKeys:
    """The JWKS of the test project: one EC public key."""

    def __init__(self) -> None:
        jwk = jwt.algorithms.ECAlgorithm.to_jwk(PRIVATE_KEY.public_key(), as_dict=True)
        self.key = jwt.PyJWK({**jwk, "kid": KID, "alg": "ES256", "use": "sig"})

    def get_signing_key_from_jwt(self, token: str) -> jwt.PyJWK:
        if jwt.get_unverified_header(token).get("kid") != KID:
            raise jwt.PyJWKClientError("unknown kid")
        return self.key


def make_token(sub: UUID | str | None = None, key=PRIVATE_KEY, alg="ES256", **claims) -> str:
    """A Supabase-style access token. Pass `claim=None` to leave one out."""
    now = int(time.time())
    payload = {
        "iss": ISSUER,
        "aud": "authenticated",
        "sub": str(sub or uuid4()),
        "iat": now,
        "exp": now + 3600,
        "role": "authenticated",
        "email": "mia@example.com",
        "user_metadata": {"full_name": "Mia Schneider"},
        "is_anonymous": False,
    } | claims
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, key, algorithm=alg, headers={"kid": KID})


def bearer(token: str | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token or make_token()}"}


# The in-memory learners (app/learners/repository.py), by their old name.
FakeLearners = InMemoryLearners


class MemoryRecorder:
    instances: list["MemoryRecorder"] = []
    session_id: UUID | None = None

    def __init__(self, learner: Learner, start_event: dict, call=None) -> None:
        self.learner, self.start_event, self.call = learner, start_event, call
        self.events: list[str] = []
        self.started = False
        self.finished: str | None = None
        self.result: dict | None = None
        MemoryRecorder.instances.append(self)

    async def start(self, on_replaced) -> None:
        self.started = True

    def observe(self, raw: str) -> None:
        self.events.append(raw)

    async def finish(self, reason: str, result: dict | None = None) -> None:
        self.finished = reason
        self.result = result


class FakeTextModel:
    """Stands in for gpt-6-luna/sol: queued replies, each a value (or a
    function of the input), an exception to raise, and how long it takes. The
    clean copy of a call is asked for beside its review, so its replies and
    calls have a queue of their own; without a reply there is none, and nothing
    else changes."""

    def __init__(self) -> None:
        self.replies: list[tuple[object, Exception | None, float]] = []
        self.calls: list[dict] = []
        self.copies: list[tuple[object, Exception | None, float]] = []
        self.copy_calls: list[dict] = []

    def reply(self, value=None, *, error: Exception | None = None,
              delay: float = 0.0) -> "FakeTextModel":
        self.replies.append((value, error, delay))
        return self

    def copy(self, value=None, *, error: Exception | None = None,
             delay: float = 0.0) -> "FakeTextModel":
        self.copies.append((value, error, delay))
        return self

    async def parse(self, schema, *, model, instructions, input, effort, timeout,
                    cache_key=None):
        from app.brain.llm import ModelFailed, Parsed, Usage

        calls, replies = ((self.copy_calls, self.copies) if schema.__name__ == "CleanCopy"
                          else (self.calls, self.replies))
        calls.append({"schema": schema, "model": model, "instructions": instructions,
                      "input": input, "effort": effort, "timeout": timeout})
        value, error, delay = (replies.pop(0) if replies
                               else (None, ModelFailed("no reply queued"), 0.0))
        async with asyncio.timeout(timeout):
            await asyncio.sleep(delay)
        if error is not None:
            raise error
        if callable(value):
            value = value(input)
        return Parsed(value, Usage(model, 1000, 0, 100), delay)


class RecordingBrain:
    """A brain that answers nothing and keeps what it was given and shown."""

    instances: list["RecordingBrain"] = []

    def __init__(self, **built_with) -> None:
        self.built_with = built_with
        self.seen: list[str] = []
        self.attached = False
        self.detached = 0
        RecordingBrain.instances.append(self)

    def attach(self, send, send_app, note) -> None:
        self.attached = True

    def observe(self, raw: str) -> None:
        self.seen.append(raw)

    async def detach(self) -> None:
        self.detached += 1


@pytest.fixture
def keys() -> InMemoryKeys:
    """The idempotency keys, one table for every in-memory repository."""
    return InMemoryKeys()


@pytest.fixture
def learners(keys: InMemoryKeys) -> FakeLearners:
    return FakeLearners(keys)


@pytest.fixture
def memories(keys: InMemoryKeys) -> InMemoryMemories:
    memories = InMemoryMemories()
    memories.keys = keys
    return memories


@pytest.fixture
def content_cache() -> ContentCache:
    """A fresh content cache per test: the topics come from that test's repo."""
    return ContentCache()


@pytest.fixture
def grammar_cards() -> InMemoryGrammar:
    """The repo's grammar cards (content/grammar/)."""
    return InMemoryGrammar()


@pytest.fixture
def grammar_cache() -> GrammarCache:
    return GrammarCache()


@pytest.fixture(autouse=True)
def _no_hosted_grammar(monkeypatch):
    """The grammar cards' real repository reads the hosted database: a test
    that builds one fails instead."""
    from app.grammar import cards

    def refuse(*_args, **_kwargs):
        raise AssertionError("a test built SqlGrammarRepository")

    monkeypatch.setattr(cards.SqlGrammarRepository, "__init__", refuse)


@pytest.fixture
def reviews() -> list:
    """Session ids whose review the route started."""
    return []


@pytest.fixture
def notebook() -> InMemoryNotebook:
    return InMemoryNotebook()


@pytest.fixture
def topics(memories: InMemoryMemories, keys: InMemoryKeys) -> InMemoryTopics:
    """The repo's topics (content/topics/); words kept through "Merken" land in
    `memories`, as the tutor's do."""
    return InMemoryTopics(memories, keys=keys)


@pytest.fixture(autouse=True)
def _no_hosted_topics(monkeypatch):
    """The topics' real repository reads the hosted database (`.env`): a test
    that builds one fails instead."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("a test built SqlTopicRepository")

    monkeypatch.setattr(topic_repository.SqlTopicRepository, "__init__", refuse)


@pytest.fixture(autouse=True)
def _no_hosted_notebook(monkeypatch):
    """The notebook's real repository reads the hosted database (`.env`):
    a test that builds one fails instead."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("a test built SqlNotebookRepository")

    monkeypatch.setattr(notebook_repository.SqlNotebookRepository, "__init__", refuse)


@pytest.fixture
def calls() -> InMemoryCallLog:
    return InMemoryCallLog()


@pytest.fixture
def level_talks() -> InMemoryLevelTalks:
    return InMemoryLevelTalks()


@pytest.fixture
def course_state() -> InMemoryCourseState:
    return InMemoryCourseState()


@pytest.fixture(autouse=True)
def _no_hosted_course_state(monkeypatch):
    """The course state's real repository writes the hosted database: a test
    that builds one fails instead."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("a test built SqlCourseState")

    monkeypatch.setattr(course_state_repository.SqlCourseState, "__init__", refuse)


@pytest.fixture
def client(learners: FakeLearners, memories: InMemoryMemories, reviews: list,
           notebook: InMemoryNotebook, topics: InMemoryTopics,
           content_cache: ContentCache, calls: InMemoryCallLog,
           course_state: InMemoryCourseState, grammar_cards: InMemoryGrammar,
           grammar_cache: GrammarCache, level_talks: InMemoryLevelTalks):
    MemoryRecorder.instances.clear()
    RecordingBrain.instances.clear()
    app.dependency_overrides[get_settings] = lambda: settings(live_voices="cedar,marin")
    app.dependency_overrides[get_verifier] = lambda: TokenVerifier(ISSUER, StaticKeys())
    app.dependency_overrides[get_learner_repo] = lambda: learners
    app.dependency_overrides[get_recorder_factory] = lambda: MemoryRecorder
    app.dependency_overrides[get_brain_factory] = lambda: RecordingBrain
    app.dependency_overrides[get_memory_repo] = lambda: memories
    app.dependency_overrides[get_review_spawner] = lambda: reviews.append
    app.dependency_overrides[get_notebook_repo] = lambda: notebook
    app.dependency_overrides[get_topic_repo] = lambda: topics
    app.dependency_overrides[get_call_log] = lambda: calls
    app.dependency_overrides[get_content_cache] = lambda: content_cache
    app.dependency_overrides[get_course_state] = lambda: course_state
    app.dependency_overrides[get_level_talks] = lambda: level_talks
    app.dependency_overrides[get_grammar_repo] = lambda: grammar_cards
    app.dependency_overrides[get_grammar_cache] = lambda: grammar_cache
    app.dependency_overrides[get_extras] = lambda: ()  # a feature's own tests bring theirs
    yield TestClient(app)
    app.dependency_overrides.clear()
