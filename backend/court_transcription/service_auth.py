"""Service-to-service bearer token verification.

The existing web UI continues to use Firebase ID tokens. External systems use
short-lived IntelliScribe service tokens so they never need a human user's
email, password, or browser session. The token format is intentionally small
and dependency-free; production deployments should keep the keyring in a
secret manager and rotate key ids without changing client scopes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any, Mapping


TOKEN_PREFIX = "ist1"


class ServiceTokenError(ValueError):
    """Raised when a service token is malformed or fails verification."""


@dataclass(frozen=True)
class ServiceClaims:
    client_id: str
    subject: str
    audience: str
    court_id: str
    scopes: frozenset[str]
    issued_at: int
    expires_at: int
    token_id: str


def _b64decode(value: str) -> bytes:
    try:
        padding = "=" * (-len(value) % 4)
        return base64.urlsafe_b64decode((value + padding).encode("ascii"))
    except (ValueError, UnicodeError) as exc:
        raise ServiceTokenError("invalid base64 token segment") from exc


def _json_segment(value: str) -> dict[str, Any]:
    try:
        decoded = json.loads(_b64decode(value).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ServiceTokenError("invalid JSON token segment") from exc
    if not isinstance(decoded, dict):
        raise ServiceTokenError("token segment must be an object")
    return decoded


def _required_string(payload: Mapping[str, Any], name: str, max_length: int = 256) -> str:
    value = payload.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ServiceTokenError(f"missing or invalid {name}")
    return value.strip()


def _required_epoch(payload: Mapping[str, Any], name: str) -> int:
    value = payload.get(name)
    if isinstance(value, bool):
        raise ServiceTokenError(f"invalid {name}")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ServiceTokenError(f"missing or invalid {name}") from exc
    if parsed <= 0:
        raise ServiceTokenError(f"invalid {name}")
    return parsed


def verify_service_token(
    token: str,
    keyring: Mapping[str, str],
    audience: str,
    clock_skew_seconds: int = 60,
    now: int | None = None,
) -> ServiceClaims:
    """Verify an IntelliScribe service token using a rotating HMAC keyring.

    Token format: ``ist1.<header>.<claims>.<signature>`` where header contains
    ``kid`` and ``alg=HS256``. The signed claims include client identity,
    audience, court, scopes, issued/expiry times, and a unique token id.
    """
    if not token or len(token) > 16_384:
        raise ServiceTokenError("invalid token length")
    parts = token.split(".")
    if len(parts) != 4 or parts[0] != TOKEN_PREFIX:
        raise ServiceTokenError("invalid token format")

    header = _json_segment(parts[1])
    claims = _json_segment(parts[2])
    if header.get("alg") != "HS256":
        raise ServiceTokenError("unsupported token algorithm")
    kid = _required_string(header, "kid", max_length=100)
    secret = keyring.get(kid)
    if not isinstance(secret, str) or len(secret) < 32:
        raise ServiceTokenError("unknown service key")

    signing_input = f"{parts[0]}.{parts[1]}.{parts[2]}".encode("ascii")
    expected = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    supplied = _b64decode(parts[3])
    if not hmac.compare_digest(expected, supplied):
        raise ServiceTokenError("invalid token signature")

    if claims.get("typ") != "service":
        raise ServiceTokenError("invalid token type")
    client_id = _required_string(claims, "client_id", max_length=120)
    subject = _required_string(claims, "sub", max_length=160)
    token_audience = _required_string(claims, "aud", max_length=200)
    if not hmac.compare_digest(token_audience, audience):
        raise ServiceTokenError("invalid token audience")
    court_id = _required_string(claims, "court_id", max_length=128)
    token_id = _required_string(claims, "jti", max_length=160)

    raw_scopes = claims.get("scopes")
    if not isinstance(raw_scopes, list) or not raw_scopes or any(not isinstance(s, str) for s in raw_scopes):
        raise ServiceTokenError("invalid scopes")
    scopes = frozenset(s.strip() for s in raw_scopes if s.strip())
    if not scopes:
        raise ServiceTokenError("invalid scopes")

    issued_at = _required_epoch(claims, "iat")
    expires_at = _required_epoch(claims, "exp")
    if expires_at <= issued_at or expires_at - issued_at > 3600:
        raise ServiceTokenError("invalid token lifetime")

    current = int(time.time()) if now is None else int(now)
    skew = max(0, int(clock_skew_seconds))
    if issued_at > current + skew or expires_at < current - skew:
        raise ServiceTokenError("token is not currently valid")

    return ServiceClaims(
        client_id=client_id,
        subject=subject,
        audience=token_audience,
        court_id=court_id,
        scopes=scopes,
        issued_at=issued_at,
        expires_at=expires_at,
        token_id=token_id,
    )
