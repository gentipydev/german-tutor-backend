"""Test doubles: a signing key that stands in for the Supabase project's, an
in-memory learner store and a recorder that keeps everything in memory.
No test here touches the network or a database (see tests/integration)."""

import time
from datetime import UTC, datetime
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.security import AuthUser, TokenVerifier, get_verifier
from app.learners.repository import get_learner_repo
from app.learners.schemas import History, Learner, LearnerPatch, first_name
from app.main import app
from app.sessions.recorder import get_recorder_factory

SUPABASE_URL = "https://test-ref.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
KID = "test-key"
PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())


def settings(**kw) -> Settings:
    return Settings(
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


class FakeLearners:
    def __init__(self) -> None:
        self.rows: dict[UUID, Learner] = {}
        self.histories: dict[UUID, History] = {}

    async def get_or_create(self, user: AuthUser) -> Learner:
        if user.id not in self.rows:
            self.rows[user.id] = Learner(id=user.id, display_name=first_name(user.full_name))
        return self.rows[user.id]

    async def update(self, learner_id: UUID, patch: LearnerPatch) -> Learner:
        self.rows[learner_id] = patch.apply(self.rows[learner_id], datetime.now(UTC))
        return self.rows[learner_id]

    async def history(self, learner_id: UUID) -> History:
        return self.histories.get(learner_id, History())


class MemoryRecorder:
    instances: list["MemoryRecorder"] = []

    def __init__(self, learner: Learner, start_event: dict) -> None:
        self.learner, self.start_event = learner, start_event
        self.events: list[str] = []
        self.started = False
        self.finished: str | None = None
        MemoryRecorder.instances.append(self)

    async def start(self) -> None:
        self.started = True

    def observe(self, raw: str) -> None:
        self.events.append(raw)

    async def finish(self, reason: str) -> None:
        self.finished = reason


@pytest.fixture
def learners() -> FakeLearners:
    return FakeLearners()


@pytest.fixture
def client(learners: FakeLearners):
    MemoryRecorder.instances.clear()
    app.dependency_overrides[get_settings] = lambda: settings(live_voices="cedar,marin")
    app.dependency_overrides[get_verifier] = lambda: TokenVerifier(ISSUER, StaticKeys())
    app.dependency_overrides[get_learner_repo] = lambda: learners
    app.dependency_overrides[get_recorder_factory] = lambda: MemoryRecorder
    yield TestClient(app)
    app.dependency_overrides.clear()
