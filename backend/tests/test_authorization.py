from __future__ import annotations

import time

import pytest
from fastapi import HTTPException

from court_transcription import api_server


def test_recent_authentication_rejects_missing_auth_time() -> None:
    with pytest.raises(HTTPException) as exc_info:
        api_server._require_recent_authentication({})

    assert exc_info.value.status_code == 401
    assert "recent administrator authentication" in str(exc_info.value.detail).lower()


def test_recent_authentication_rejects_stale_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_server, "MAX_ADMIN_AUTH_AGE_SECONDS", 900)

    with pytest.raises(HTTPException) as exc_info:
        api_server._require_recent_authentication({"auth_time": int(time.time()) - 901})

    assert exc_info.value.status_code == 401


def test_recent_authentication_accepts_recent_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_server, "MAX_ADMIN_AUTH_AGE_SECONDS", 900)

    api_server._require_recent_authentication({"auth_time": int(time.time()) - 30})


def test_admin_requires_recent_authentication(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_server, "FIREBASE_PROJECT_ID", "court-project")
    monkeypatch.setattr(
        api_server,
        "_verify_firebase_claims",
        lambda token: {"sub": "admin-1", "auth_time": int(time.time()) - 901},
    )

    with pytest.raises(HTTPException) as exc_info:
        api_server._require_admin_user("Bearer token")

    assert exc_info.value.status_code == 401


def test_admin_role_is_checked_after_recent_authentication(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api_server, "FIREBASE_PROJECT_ID", "court-project")
    monkeypatch.setattr(
        api_server,
        "_verify_firebase_claims",
        lambda token: {"sub": "staff-1", "auth_time": int(time.time()) - 30},
    )
    monkeypatch.setattr(api_server, "_fetch_firestore_user", lambda project, uid, token: {"role": "Staff User"})

    with pytest.raises(HTTPException) as exc_info:
        api_server._require_admin_user("Bearer token")

    assert exc_info.value.status_code == 403
