from __future__ import annotations

from io import BytesIO

from fastapi import UploadFile

from court_transcription.api_server import _safe_filename, _validate_upload_file
from court_transcription.security import InMemoryRateLimiter


def test_rate_limiter_rejects_bursts_and_returns_retry_after() -> None:
    limiter = InMemoryRateLimiter()

    assert limiter.check("client", 2, 60) == (True, 0)
    assert limiter.check("client", 2, 60) == (True, 0)
    allowed, retry_after = limiter.check("client", 2, 60)

    assert allowed is False
    assert retry_after >= 1


def test_filename_cannot_escape_storage_path() -> None:
    safe = _safe_filename(r"..\..\court\hearing.wav", "audio")

    assert safe == "hearing.wav"
    assert ".." not in safe
    assert "/" not in safe
    assert "\\" not in safe


def test_upload_validation_rejects_unsupported_content_type() -> None:
    upload = UploadFile(
        filename="hearing.wav",
        file=BytesIO(b"not-a-real-audio-file"),
        headers={"content-type": "application/x-shockwave-flash"},
    )

    try:
        _validate_upload_file(upload)
    except Exception as exc:
        assert "content type" in str(exc.detail).lower()
    else:
        raise AssertionError("Unsupported content type was accepted")
