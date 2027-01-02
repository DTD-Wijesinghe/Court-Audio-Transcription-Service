from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class OutputState(str, Enum):
    DRAFT = "draft"
    STAGED = "staged"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    DELIVERED = "delivered"


class StagingPolicyError(PermissionError):
    """Raised when attempting to overwrite immutable final outputs or skip review."""


def compute_sha256(content: str | bytes) -> str:
    data = content.encode("utf-8") if isinstance(content, str) else content
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class OutputMetadata:
    model_version: str
    prompt_version: str
    input_checksum: str
    output_checksum: str
    generated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class StagedOutput:
    output_id: str
    resource_id: str
    output_type: str  # transcript, proceeding, summary, translation
    language: str     # si, ta, en
    version: int
    content: str
    metadata: OutputMetadata
    state: OutputState = OutputState.STAGED
    approved_by: Optional[str] = None
    approval_note: Optional[str] = None
    approved_at: Optional[datetime] = None


def create_staged_output(
    *,
    output_id: str,
    resource_id: str,
    output_type: str,
    language: str,
    version: int,
    content: str,
    model_version: str,
    prompt_version: str,
    input_source_text: str | bytes,
) -> StagedOutput:
    return StagedOutput(
        output_id=output_id,
        resource_id=resource_id,
        output_type=output_type,
        language=language,
        version=version,
        content=content,
        state=OutputState.STAGED,
        metadata=OutputMetadata(
            model_version=model_version,
            prompt_version=prompt_version,
            input_checksum=compute_sha256(input_source_text),
            output_checksum=compute_sha256(content),
        ),
    )


def approve_output(
    output: StagedOutput,
    *,
    expected_version: int,
    reviewer_id: str,
    approval_note: str = "",
) -> StagedOutput:
    """
    Transitions a staged/in_review output to an immutable APPROVED record.
    Prevents approving stale versions or overwriting already-approved outputs.
    """
    if output.state in {OutputState.APPROVED, OutputState.DELIVERED}:
        raise StagingPolicyError("Approved outputs are immutable; create a new version instead.")

    if output.version != expected_version:
        raise StagingPolicyError(
            f"Version mismatch: expected version {expected_version}, found {output.version}."
        )

    if not reviewer_id.strip():
        raise StagingPolicyError("An authorized reviewer identity is required to approve outputs.")

    output.state = OutputState.APPROVED
    output.approved_by = reviewer_id.strip()
    output.approval_note = approval_note.strip() or None
    output.approved_at = datetime.now(timezone.utc)
    return output