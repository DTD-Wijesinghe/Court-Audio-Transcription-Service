from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Dict, Optional, Set


class ProcessingState(str, Enum):
    ACCEPTED = "accepted"
    QUEUED = "queued"
    PROCESSING = "processing"
    STAGED = "staged"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    DELIVERED = "delivered"
    FAILED = "failed"


class InvalidStateTransitionError(ValueError):
    """Raised when an invalid job state transition is attempted."""


ALLOWED_TRANSITIONS: Dict[ProcessingState, Set[ProcessingState]] = {
    ProcessingState.ACCEPTED: {ProcessingState.QUEUED, ProcessingState.FAILED},
    ProcessingState.QUEUED: {ProcessingState.PROCESSING, ProcessingState.FAILED},
    ProcessingState.PROCESSING: {ProcessingState.STAGED, ProcessingState.FAILED},
    ProcessingState.STAGED: {ProcessingState.IN_REVIEW, ProcessingState.FAILED},
    ProcessingState.IN_REVIEW: {
        ProcessingState.APPROVED,
        ProcessingState.STAGED,
        ProcessingState.FAILED,
    },
    ProcessingState.APPROVED: {ProcessingState.DELIVERED, ProcessingState.FAILED},
    ProcessingState.DELIVERED: set(),
    ProcessingState.FAILED: {ProcessingState.QUEUED},  # explicit retry only
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class JobStateRecord:
    job_id: str
    state: ProcessingState = ProcessingState.ACCEPTED
    stage: str = "accepted"
    retry_count: int = 0
    max_retries: int = 5
    next_retry_at: Optional[datetime] = None
    last_error: Optional[str] = None
    updated_at: datetime = field(default_factory=utc_now)

    def transition_to(self, target: ProcessingState, stage: Optional[str] = None) -> None:
        if target not in ALLOWED_TRANSITIONS[self.state]:
            raise InvalidStateTransitionError(
                f"Cannot transition job {self.job_id} from '{self.state.value}' to '{target.value}'."
            )
        self.state = target
        self.stage = stage or target.value
        self.updated_at = utc_now()
        if target != ProcessingState.FAILED:
            self.last_error = None
            self.next_retry_at = None

    def schedule_retry(self, error_message: str, backoff_seconds: Optional[int] = None) -> bool:
        """
        Records a retryable failure on the SAME job (no hidden second job).
        Returns True if retry is scheduled, False if retries are exhausted.
        """
        self.last_error = error_message[:1000]
        self.retry_count += 1
        self.updated_at = utc_now()

        if self.retry_count > self.max_retries:
            self.state = ProcessingState.FAILED
            self.stage = "failed_exhausted"
            self.next_retry_at = None
            return False

        # Exponential backoff: 60s, 300s, 900s, 3600s, 21600s
        default_schedule = [60, 300, 900, 3600, 21600]
        delay = (
            backoff_seconds
            if backoff_seconds is not None
            else default_schedule[min(self.retry_count - 1, len(default_schedule) - 1)]
        )
        self.next_retry_at = utc_now() + timedelta(seconds=delay)
        self.state = ProcessingState.QUEUED
        self.stage = "retry_scheduled"
        return True