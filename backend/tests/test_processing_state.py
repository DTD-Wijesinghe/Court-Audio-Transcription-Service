import pytest
from court_transcription.processing_state import (
    InvalidStateTransitionError,
    JobStateRecord,
    ProcessingState,
)


def test_happy_path_transitions():
    job = JobStateRecord(job_id="job_1")
    job.transition_to(ProcessingState.QUEUED)
    job.transition_to(ProcessingState.PROCESSING)
    job.transition_to(ProcessingState.STAGED)
    job.transition_to(ProcessingState.IN_REVIEW)
    job.transition_to(ProcessingState.APPROVED)
    job.transition_to(ProcessingState.DELIVERED)
    assert job.state == ProcessingState.DELIVERED


def test_invalid_transition_raises():
    job = JobStateRecord(job_id="job_2")
    with pytest.raises(InvalidStateTransitionError):
        job.transition_to(ProcessingState.APPROVED)


def test_retry_exhaustion():
    job = JobStateRecord(job_id="job_3", max_retries=2)
    assert job.schedule_retry("temp timeout", backoff_seconds=1) is True
    assert job.retry_count == 1
    assert job.schedule_retry("temp timeout", backoff_seconds=1) is True
    assert job.retry_count == 2
    assert job.schedule_retry("permanent failure", backoff_seconds=1) is False
    assert job.state == ProcessingState.FAILED
