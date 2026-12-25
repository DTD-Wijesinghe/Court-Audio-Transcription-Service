from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


@dataclass(frozen=True)
class EventEnvelope:
    event_type: str
    resource_id: str
    court_id: str
    version: int
    state: str
    correlation_id: str
    outputs: list[str] = field(default_factory=list)
    event_id: str = field(default_factory=lambda: f"evt_{uuid4().hex}")
    occurred_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class DeliveryAttempt:
    attempt_number: int
    status: str  # "pending" | "delivered" | "retrying" | "dead_letter"
    response_code: int | None = None
    error: str | None = None
    next_retry_at: str | None = None
    attempted_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
