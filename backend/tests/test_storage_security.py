
import pytest

from court_transcription import storage_security


def test_validate_s3_aes256(monkeypatch):
    monkeypatch.setattr(
        storage_security, "S3_SERVER_SIDE_ENCRYPTION", "AES256"
    )
    monkeypatch.setattr(storage_security, "S3_KMS_KEY_ID", "")

    result = storage_security.validate_s3_encryption()

    assert result == {"ServerSideEncryption": "AES256"}


def test_validate_s3_kms(monkeypatch):
    monkeypatch.setattr(
        storage_security, "S3_SERVER_SIDE_ENCRYPTION", "aws:kms"
    )
    monkeypatch.setattr(
        storage_security, "S3_KMS_KEY_ID", "test-kms-key-id"
    )

    result = storage_security.validate_s3_encryption()

    assert result == {
        "ServerSideEncryption": "aws:kms",
        "SSEKMSKeyId": "test-kms-key-id",
    }


def test_kms_requires_key_id(monkeypatch):
    monkeypatch.setattr(
        storage_security, "S3_SERVER_SIDE_ENCRYPTION", "aws:kms"
    )
    monkeypatch.setattr(storage_security, "S3_KMS_KEY_ID", "")

    with pytest.raises(ValueError, match="S3_KMS_KEY_ID"):
        storage_security.validate_s3_encryption()


def test_rejects_unsupported_encryption(monkeypatch):
    monkeypatch.setattr(
        storage_security, "S3_SERVER_SIDE_ENCRYPTION", "invalid"
    )

    with pytest.raises(ValueError, match="Unsupported"):
        storage_security.validate_s3_encryption()


def test_storage_status(monkeypatch):
    monkeypatch.setattr(storage_security, "S3_BUCKET", "test-s3-bucket")
    monkeypatch.setattr(storage_security, "INPUT_BUCKET", "test-input")
    monkeypatch.setattr(storage_security, "OUTPUT_BUCKET", "test-output")
    monkeypatch.setattr(
        storage_security, "S3_SERVER_SIDE_ENCRYPTION", "AES256"
    )

    status = storage_security.get_storage_security_status()

    assert status.s3_configured is True
    assert status.s3_encryption == "AES256"
    assert status.s3_kms_key_configured is False
    assert status.gcs_input_configured is True
    assert status.gcs_output_configured is True
    assert status.ready is True


def test_storage_status_not_ready_without_gcs(monkeypatch):
    monkeypatch.setattr(storage_security, "S3_BUCKET", "test-s3-bucket")
    monkeypatch.setattr(storage_security, "INPUT_BUCKET", "")
    monkeypatch.setattr(storage_security, "OUTPUT_BUCKET", "test-output")
    monkeypatch.setattr(
        storage_security, "S3_SERVER_SIDE_ENCRYPTION", "AES256"
    )

    status = storage_security.get_storage_security_status()

    assert status.ready is False
