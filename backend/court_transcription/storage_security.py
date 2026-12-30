
from __future__ import annotations

from dataclasses import dataclass

from .config import (
    INPUT_BUCKET,
    OUTPUT_BUCKET,
    S3_BUCKET,
    S3_KMS_KEY_ID,
    S3_SERVER_SIDE_ENCRYPTION,
)


@dataclass(frozen=True)
class StorageSecurityStatus:
    """Application-level storage security configuration status."""

    s3_configured: bool
    s3_encryption: str
    s3_kms_key_configured: bool
    gcs_input_configured: bool
    gcs_output_configured: bool

    @property
    def ready(self) -> bool:
        return (
            self.s3_configured
            and self.s3_encryption in ("AES256", "aws:kms")
            and (
                self.s3_encryption != "aws:kms"
                or self.s3_kms_key_configured
            )
            and self.gcs_input_configured
            and self.gcs_output_configured
        )


def validate_s3_encryption() -> dict[str, str]:
    """Validate S3 encryption configuration without contacting AWS."""

    algorithm = (S3_SERVER_SIDE_ENCRYPTION or "").strip().lower()

    if algorithm == "aes256":
        return {"ServerSideEncryption": "AES256"}

    if algorithm == "aws:kms":
        if not S3_KMS_KEY_ID:
            raise ValueError(
                "S3_KMS_KEY_ID is required when "
                "S3_SERVER_SIDE_ENCRYPTION=aws:kms."
            )

        return {
            "ServerSideEncryption": "aws:kms",
            "SSEKMSKeyId": S3_KMS_KEY_ID,
        }

    raise ValueError(
        f"Unsupported S3 encryption algorithm: "
        f"{S3_SERVER_SIDE_ENCRYPTION}"
    )


def get_storage_security_status() -> StorageSecurityStatus:
    """Return application configuration readiness, not cloud verification."""

    encryption = validate_s3_encryption()

    return StorageSecurityStatus(
        s3_configured=bool(S3_BUCKET),
        s3_encryption=encryption["ServerSideEncryption"],
        s3_kms_key_configured=("SSEKMSKeyId" in encryption),
        gcs_input_configured=bool(INPUT_BUCKET),
        gcs_output_configured=bool(OUTPUT_BUCKET),
    )
