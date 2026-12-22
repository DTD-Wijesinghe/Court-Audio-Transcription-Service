from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from court_transcription import api_server
from court_transcription.idempotency import (
    IdempotencyConflictError,
    InMemoryIdempotencyStore,
    InvalidIdempotencyKeyError,
    validate_idempotency_key,
)


def _fake_user() -> api_server.AuthenticatedUser:
    return api_server.AuthenticatedUser(
        uid="user-123",
        project_id="proj-1",
        court="Colombo High Court 01",
        court_slug="colombo-high-court-01",
        display_name="Test User",
        username="testuser",
        email="test@example.com",
        token="tok",
    )


class TestApiEdge(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(api_server.app, base_url="http://localhost")
        api_server.app.dependency_overrides[api_server._require_authenticated_user] = _fake_user
        api_server._idempotency_store = InMemoryIdempotencyStore()

    def tearDown(self) -> None:
        api_server.app.dependency_overrides.clear()

    def test_v1_health_and_openapi_published(self) -> None:
        health_res = self.client.get("/api/v1/health")
        self.assertEqual(health_res.status_code, 200)
        self.assertEqual(health_res.headers.get("X-API-Version"), "v1")
        self.assertTrue(health_res.headers.get("X-Request-ID"))
        self.assertEqual(health_res.headers.get("X-Content-Type-Options"), "nosniff")

        openapi_res = self.client.get("/api/v1/openapi.json")
        self.assertEqual(openapi_res.status_code, 200)
        paths = openapi_res.json().get("paths", {})
        self.assertIn("/api/v1/uploads", paths)
        self.assertIn("/api/v1/transcripts/{item_id}/finalize", paths)

    def test_invalid_idempotency_key_rejected(self) -> None:
        with self.assertRaises(InvalidIdempotencyKeyError):
            validate_idempotency_key("   ")
        with self.assertRaises(InvalidIdempotencyKeyError):
            validate_idempotency_key("bad key with spaces!")

        res = self.client.post(
            "/api/v1/transcripts/abc/finalize",
            headers={"Idempotency-Key": "invalid key!"},
            json={"content": "hello"},
        )
        self.assertEqual(res.status_code, 400)

    def test_idempotency_replay_and_conflict_on_finalize(self) -> None:
        item_id = api_server._encode_id("2026-12-22", "CASE_1")
        expected_item = {"id": item_id, "finalized": True, "finalizedTranscriptText": "Verified text"}

        with patch.object(api_server, "_write_finalized_transcript", return_value=expected_item) as mock_finalize:
            first = self.client.post(
                f"/api/v1/transcripts/{item_id}/finalize",
                headers={"Idempotency-Key": "finalize-key-1"},
                json={"content": "Verified text"},
            )
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.headers.get("X-Idempotent-Replay"), "false")
            self.assertEqual(first.json(), expected_item)
            self.assertEqual(mock_finalize.call_count, 1)

            replay = self.client.post(
                f"/api/v1/transcripts/{item_id}/finalize",
                headers={"Idempotency-Key": "finalize-key-1"},
                json={"content": "Verified text"},
            )
            self.assertEqual(replay.status_code, 200)
            self.assertEqual(replay.headers.get("X-Idempotent-Replay"), "true")
            self.assertEqual(replay.json(), expected_item)
            self.assertEqual(mock_finalize.call_count, 1)

            conflict = self.client.post(
                f"/api/v1/transcripts/{item_id}/finalize",
                headers={"Idempotency-Key": "finalize-key-1"},
                json={"content": "Different text"},
            )
            self.assertEqual(conflict.status_code, 409)

    def test_idempotency_store_in_progress_conflict(self) -> None:
        store = InMemoryIdempotencyStore()
        state, entry = store.acquire("scope:1", "fp-a")
        self.assertEqual(state, "acquired")
        self.assertIsNone(entry)
        with self.assertRaises(IdempotencyConflictError):
            store.acquire("scope:1", "fp-a")
        store.release("scope:1")
        state2, _ = store.acquire("scope:1", "fp-a")
        self.assertEqual(state2, "acquired")

    def test_request_validation_and_body_limits(self) -> None:
        empty_edit = self.client.put(
            "/api/v1/transcripts/abc/edited",
            json={"content": ""},
        )
        self.assertEqual(empty_edit.status_code, 422)

        oversized = self.client.put(
            "/api/v1/transcripts/abc/edited",
            headers={"Content-Length": str(api_server.MAX_JSON_BODY_BYTES + 1)},
            json={"content": "hi"},
        )
        self.assertEqual(oversized.status_code, 413)

        bad_job = self.client.get("/api/v1/jobs/bad$job!id")
        self.assertEqual(bad_job.status_code, 400)


if __name__ == "__main__":
    unittest.main()

