"""Who may call the API: a Supabase Auth user, identified by the access token
the app got when they signed in with Google.

Tokens are verified here, against the project's published signing keys
(JWKS), so no request waits on Supabase. The keys are cached and fetched
again when a token names one we haven't seen, which covers key rotation."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, ClassVar, Protocol
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, WebSocket, WebSocketException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings


@dataclass(frozen=True)
class AuthUser:
    id: UUID
    email: str | None = None
    full_name: str | None = None


class AuthUnavailable(Exception):
    """The signing keys could not be fetched: our problem, not the token's."""


class KeySource(Protocol):
    def get_signing_key_from_jwt(self, token: str) -> jwt.PyJWK: ...


class TokenVerifier:
    ALGORITHMS: ClassVar[tuple[str, ...]] = ("ES256", "RS256")

    def __init__(
        self,
        issuer: str,
        keys: KeySource,
        audience: str = "authenticated",
        leeway: int = 30,
    ) -> None:
        self.issuer = issuer
        self.audience = audience
        self.leeway = leeway
        self._keys = keys

    def verify(self, token: str) -> AuthUser:
        """The user the token belongs to. Raises PermissionError if it isn't a
        valid, current access token for this project."""
        if not token:
            raise PermissionError("no token")
        try:
            key = self._keys.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=self.ALGORITHMS,
                audience=self.audience,
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": ["exp", "iat", "sub"]},
            )
            user_id = UUID(claims["sub"])
        except jwt.PyJWKClientConnectionError as e:
            raise AuthUnavailable(str(e)) from e
        except (jwt.PyJWTError, ValueError) as e:
            raise PermissionError(str(e)) from e
        if claims.get("is_anonymous"):
            raise PermissionError("anonymous sessions are not accepted")
        meta = claims.get("user_metadata")
        meta = meta if isinstance(meta, dict) else {}
        name = meta.get("full_name") or meta.get("name")
        return AuthUser(
            id=user_id,
            email=claims.get("email") or None,
            full_name=name if isinstance(name, str) and name.strip() else None,
        )


@lru_cache
def _verifier_for(issuer: str) -> TokenVerifier:
    keys = jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", lifespan=600, timeout=5)
    return TokenVerifier(issuer, keys)


def get_verifier(settings: Annotated[Settings, Depends(get_settings)]) -> TokenVerifier:
    return _verifier_for(settings.auth_issuer)


_bearer = HTTPBearer(auto_error=False)

def auth_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[TokenVerifier, Depends(get_verifier)],
) -> AuthUser:
    try:
        return verifier.verify(creds.credentials if creds else "")
    except AuthUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "sign-in check unavailable") from None
    except PermissionError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


def auth_user_ws(
    websocket: WebSocket,
    verifier: Annotated[TokenVerifier, Depends(get_verifier)],
) -> AuthUser:
    header = websocket.headers.get("authorization", "")
    token = header.removeprefix("Bearer ").strip()
    try:
        return verifier.verify(token)
    except AuthUnavailable:
        # As an HTTP answer: a socket closed before it is accepted reaches the
        # phone as a 403, which means "sign in again" there.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "sign-in check unavailable") from None
    except PermissionError:
        raise WebSocketException(status.WS_1008_POLICY_VIOLATION, "invalid token") from None
