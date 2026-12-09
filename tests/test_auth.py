import time
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from starlette.websockets import WebSocketDisconnect

from app.core.security import AuthUnavailable, TokenVerifier
from tests.conftest import ISSUER, KID, StaticKeys, bearer, make_token


def test_health_needs_no_token(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_valid_token_is_accepted(client):
    r = client.get("/v1/client-config", headers=bearer())
    assert r.status_code == 200
    assert r.json() == {"sample_rate": 24000}


def test_missing_token_is_rejected(client):
    r = client.get("/v1/client-config")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(make_token(exp=int(time.time()) - 120), id="expired"),
        pytest.param(make_token(iss="https://other.supabase.co/auth/v1"), id="wrong-issuer"),
        pytest.param(make_token(aud="anon"), id="wrong-audience"),
        pytest.param(make_token(sub="not-a-uuid"), id="sub-not-uuid"),
        pytest.param(make_token(exp=None), id="no-exp"),
        pytest.param(make_token(is_anonymous=True), id="anonymous"),
        pytest.param(
            make_token(key=ec.generate_private_key(ec.SECP256R1())), id="other-signing-key"
        ),
        pytest.param(make_token(key="a-shared-secret-at-least-32-bytes-long", alg="HS256"), id="hs256"),
        pytest.param(
            jwt.encode(
                {"sub": str(uuid4()), "iss": ISSUER, "aud": "authenticated",
                 "iat": int(time.time()), "exp": int(time.time()) + 60},
                None, algorithm="none", headers={"kid": KID},
            ),
            id="alg-none",
        ),
        pytest.param("garbage", id="not-a-jwt"),
    ],
)
def test_bad_tokens_are_rejected(client, token):
    assert client.get("/v1/client-config", headers=bearer(token)).status_code == 401


def test_verifier_reads_identity_from_claims():
    sub = uuid4()
    user = TokenVerifier(ISSUER, StaticKeys()).verify(make_token(sub))
    assert user.id == sub
    assert user.email == "mia@example.com"
    assert user.full_name == "Mia Schneider"


def test_unreachable_keys_are_a_503_not_a_401(client):
    class Down:
        def get_signing_key_from_jwt(self, token):
            raise jwt.PyJWKClientConnectionError("timed out")

    from app.core.security import get_verifier
    from app.main import app

    app.dependency_overrides[get_verifier] = lambda: TokenVerifier(ISSUER, Down())
    assert client.get("/v1/client-config", headers=bearer()).status_code == 503
    with pytest.raises(AuthUnavailable):
        TokenVerifier(ISSUER, Down()).verify(make_token())


def test_live_rejects_bad_token(client):
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/v1/live", headers=bearer("x")) as ws:
            ws.receive_text()
    assert e.value.code == 1008


def test_live_rejects_missing_token(client):
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/v1/live") as ws:
            ws.receive_text()
    assert e.value.code == 1008

