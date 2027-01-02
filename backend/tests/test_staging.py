import pytest
from court_transcription.staging import (
    OutputState,
    StagingPolicyError,
    approve_output,
    compute_sha256,
    create_staged_output,
)


def test_create_staged_output_sets_metadata_and_checksums():
    raw_input = "Original court audio transcript text."
    generated = "Edited summary text."
    out = create_staged_output(
        output_id="out_1",
        resource_id="res_1",
        output_type="summary",
        language="en",
        version=1,
        content=generated,
        model_version="gemini-2.5-pro",
        prompt_version="v1.0",
        input_source_text=raw_input,
    )
    assert out.state == OutputState.STAGED
    assert out.metadata.input_checksum == compute_sha256(raw_input)
    assert out.metadata.output_checksum == compute_sha256(generated)
    assert out.approved_by is None


def test_approve_output_success():
    out = create_staged_output(
        output_id="out_2",
        resource_id="res_1",
        output_type="transcript",
        language="si",
        version=1,
        content="Verified Sinhala transcript.",
        model_version="gemini-2.5-pro",
        prompt_version="v1.0",
        input_source_text="audio_bytes_placeholder",
    )
    approved = approve_output(
        out,
        expected_version=1,
        reviewer_id="reviewer_uid_1",
        approval_note="Checked and verified.",
    )
    assert approved.state == OutputState.APPROVED
    assert approved.approved_by == "reviewer_uid_1"
    assert approved.approved_at is not None


def test_approve_output_rejects_version_mismatch():
    out = create_staged_output(
        output_id="out_3",
        resource_id="res_1",
        output_type="transcript",
        language="ta",
        version=2,
        content="Draft v2.",
        model_version="gemini-2.5-pro",
        prompt_version="v1.0",
        input_source_text="raw",
    )
    with pytest.raises(StagingPolicyError, match="Version mismatch"):
        approve_output(out, expected_version=1, reviewer_id="reviewer_uid_1")


def test_approve_output_rejects_blank_reviewer():
    out = create_staged_output(
        output_id="out_4",
        resource_id="res_1",
        output_type="proceeding",
        language="en",
        version=1,
        content="Draft proceeding.",
        model_version="gemini-2.5-pro",
        prompt_version="v1.0",
        input_source_text="raw",
    )
    with pytest.raises(StagingPolicyError, match="authorized reviewer"):
        approve_output(out, expected_version=1, reviewer_id="   ")


def test_approved_output_is_immutable():
    out = create_staged_output(
        output_id="out_5",
        resource_id="res_1",
        output_type="translation",
        language="en",
        version=1,
        content="Approved translation.",
        model_version="gemini-2.5-pro",
        prompt_version="v1.0",
        input_source_text="raw",
    )
    approve_output(out, expected_version=1, reviewer_id="reviewer_uid_1")
    with pytest.raises(StagingPolicyError, match="immutable"):
        approve_output(out, expected_version=1, reviewer_id="reviewer_uid_2")