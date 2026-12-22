from __future__ import annotations

import base64
import hashlib
import hmac
import json

import pytest

from court_transcription import api_server
from court_transcription.service_auth import ServiceTokenError, verify_service_token


SECRET = "unit-test-service-secret-that-is-at-least-32-chars"


def _b64(value: object) -> str:
    raw = json.dumps(value, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def make_token(**overrides: object) -> str:
    header = {"alg": "HS256", "kid": "client-a"}
    claims = {
        "typ": "service",
        "client_id": "client-a",
        "sub": "client-a-worker",
        "aud": "intelliscribe-api",
        "court_id": "colombo-magistrates-court",
        "scopes": ["write:transcriptions", "read:jobs"],
        "iat": 1_700_000_000,
        "exp": 1_700_000_600,
        "jti": "token-1",
    }
    claims.update(overrides)
    first = f"ist1.{_b64(header)}.{_b64(claims)}"
    signature = hmac.new(SECRET.encode(), first.encode(), hashlib.sha256).digest()
    return f"{first}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"


def test_service_token_is_verified_and_returns_scopes() -> None:
    claims = verify_service_token(
        make_token(),
        {"client-a": SECRET},
        "intelliscribe-api",
        now=1_700_000_100,
    )

    assert claims.client_id == "client-a"
    assert claims.court_id == "colombo-magistrates-court"
    assert claims.scopes == {"write:transcriptions", "read:jobs"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "other-api"},
        {"scopes": []},
        {"court_id": ""},
        {"exp": 1_700_004_000},
    ],
)
def test_service_token_rejects_invalid_claims(overrides: dict[str, object]) -> None:
    with pytest.raises(ServiceTokenError):
        verify_service_token(make_token(**overrides), {"client-a": SECRET}, "intelliscribe-api", now=1_700_000_100)


def test_service_token_rejects_tampering() -> None:
    parts = make_token().split(".")
    parts[2] = parts[2][:-1] + ("A" if parts[2][-1] != "A" else "B")
    token = ".".join(parts)

    with pytest.raises(ServiceTokenError):
        verify_service_token(token, {"client-a": SECRET}, "intelliscribe-api", now=1_700_000_100)


def test_service_token_rejects_expired_token() -> None:
    with pytest.raises(ServiceTokenError):
        verify_service_token(make_token(), {"client-a": SECRET}, "intelliscribe-api", now=1_700_001_000)


def test_api_maps_service_token_to_court_scoped_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_server, "SERVICE_AUTH_ENABLED", True)
    monkeypatch.setattr(api_server, "SERVICE_AUTH_KEYS_JSON", json.dumps({"client-a": SECRET}))
    monkeypatch.setattr(api_server, "SERVICE_AUTH_AUDIENCE", "intelliscribe-api")
    monkeypatch.setattr(api_server, "SERVICE_AUTH_CLOCK_SKEW_SECONDS", 60)
    monkeypatch.setattr(api_server.time, "time", lambda: 1_700_000_100)

    user = api_server._require_authenticated_user(f"Bearer {make_token()}")

    assert user.auth_type == "service"
    assert user.client_id == "client-a"
    assert user.uid == "service:client-a"
    assert user.court_slug == "colombo-magistrates-court"


def test_service_scope_dependency_denies_missing_scope() -> None:
    user = api_server.AuthenticatedUser(
        uid="service:client-a",
        project_id="intelliscribe-api",
        court="colombo-magistrates-court",
        court_slug="colombo-magistrates-court",
        display_name="client-a",
        username="client-a",
        email="",
        token="ist1.test",
        auth_type="service",
        client_id="client-a",
        scopes=frozenset({"read:jobs"}),
    )

    with pytest.raises(api_server.HTTPException) as exc_info:
        api_server._require_scope("approve:outputs")(user)

    assert exc_info.value.status_code == 403
