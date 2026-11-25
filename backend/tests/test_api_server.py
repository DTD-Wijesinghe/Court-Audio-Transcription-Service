
from __future__ import annotations

from fastapi.testclient import TestClient

from court_transcription import api_server
from court_transcription.api_server import (
    AuthenticatedUser,
    _require_authenticated_user,
    app,
)


def test_health_endpoint_returns_healthy_response() -> None:
    client = TestClient(app)

    response = client.get(
        "/api/health",
        headers={"host": "localhost"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["ok"] is True
    assert data["model"]
    assert data["quality"]
    assert "temporaryStorage" in data
    assert "audioProcessing" in data
    
    

def test_job_endpoint_rejects_missing_authentication() -> None:
    client = TestClient(app)

    response = client.get(
        "/api/jobs/test-job",
        headers={"host": "localhost"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication is required."
    
def _test_user() -> AuthenticatedUser:
    return AuthenticatedUser(
        uid="test-user",
        project_id="test-project",
        court="Colombo",
        court_slug="colombo",
        display_name="Test User",
        username="tester",
        email="tester@example.com",
        token="fake-token",
    )


def test_job_endpoint_rejects_different_court(
    monkeypatch,
) -> None:
    user = _test_user()

    app.dependency_overrides[_require_authenticated_user] = lambda: user
    monkeypatch.setattr(
        api_server,
        "_get_job",
        lambda job_id: {"courtSlug": "kandy"},
    )

    try:
        client = TestClient(app)
        response = client.get(
            "/api/jobs/test-job",
            headers={"host": "localhost"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Upload job does not belong to the authenticated user's court room."
    )


def test_job_endpoint_returns_404_when_court_is_missing(
    monkeypatch,
) -> None:
    user = _test_user()

    app.dependency_overrides[_require_authenticated_user] = lambda: user
    monkeypatch.setattr(
        api_server,
        "_get_job",
        lambda job_id: {},
    )

    try:
        client = TestClient(app)
        response = client.get(
            "/api/jobs/test-job",
            headers={"host": "localhost"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404
    assert response.json()["detail"] == "Upload job not found."  

