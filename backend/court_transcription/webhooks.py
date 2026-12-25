from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Protocol, Set

from court_transcription.audit_sink import AuditEvent, FileAuditSink
from court_transcription.eventing import DeliveryAttempt, EventEnvelope

RETRY_BACKOFF_SECONDS: tuple[int, ...] = (60, 300, 900, 3600, 21600)


class WebhookSender(Protocol):
    def send(self, url: str, payload: bytes, headers: Dict[str, str]) -> tuple[int, str]:
        """Return (status_code, response_body)."""


def sign_payload(secret: str, raw_body: bytes, timestamp: int) -> str:
    """Compute hex HMAC-SHA256 over '<timestamp>.<raw_body>'."""
    signing_input = f"{timestamp}.".encode("utf-8") + raw_body
    digest = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_signature(
    secret: str,
    raw_body: bytes,
    timestamp: int,
    signature_header: str,
    *,
    max_age_seconds: int = 300,
    now_epoch: Optional[int] = None,
) -> tuple[bool, str]:
    """Verify HMAC signature and reject stale/future replay timestamps."""
    now = int(time.time()) if now_epoch is None else now_epoch
    if abs(now - timestamp) > max_age_seconds:
        return False, "timestamp_out_of_window"

    expected = sign_payload(secret, raw_body, timestamp)
    if not hmac.compare_digest(expected, signature_header.strip()):
        return False, "invalid_signature"

    return True, "ok"


@dataclass
class WebhookDeliveryResult:
    delivered: bool
    dead_lettered: bool
    attempts: int
    last_status_code: Optional[int] = None
    reason: str = ""


class WebhookDispatcher:
    """Dispatches signed events with deduplication, retry backoff, and DLQ audit logging."""

    def __init__(
        self,
        sender: WebhookSender,
        signing_secret: str,
        audit_sink: Optional[FileAuditSink] = None,
        dead_letter_handler: Optional[Callable[[EventEnvelope, DeliveryAttempt], None]] = None,
        max_attempts: int = len(RETRY_BACKOFF_SECONDS) + 1,
    ) -> None:
        self._sender = sender
        self._signing_secret = signing_secret
        self._audit_sink = audit_sink
        self._dead_letter_handler = dead_letter_handler
        self._max_attempts = max_attempts
        self._seen_event_ids: Set[str] = set()

    def _record_audit(
        self,
        actor: str,
        action: str,
        resource: str,
        court: str,
        outcome: str,
        request_id: str,
        reason: str = "",
    ) -> None:
        if self._audit_sink is None:
            return
        self._audit_sink.write(
            AuditEvent(
                actor=actor,
                action=action,
                resource=resource,
                court=court,
                outcome=outcome,
                request_id=request_id,
                reason=reason,
            )
        )

    def dispatch(
        self,
        url: str,
        envelope: EventEnvelope,
        *,
        timestamp: Optional[int] = None,
        sleep_fn: Callable[[float], None] = lambda _: None,
    ) -> WebhookDeliveryResult:
        resource = getattr(envelope, "resource_id", envelope.event_id)
        court = getattr(envelope, "court_id", "unknown")
        request_id = getattr(envelope, "correlation_id", envelope.event_id)

        if envelope.event_id in self._seen_event_ids:
            self._record_audit(
                "webhook_dispatcher",
                "webhook.deliver",
                resource,
                court,
                "deny",
                request_id,
                "duplicate_event_id",
            )
            return WebhookDeliveryResult(
                delivered=False,
                dead_lettered=False,
                attempts=0,
                reason="duplicate_event_id",
            )

        raw_body = json.dumps(
            {
                "event_id": envelope.event_id,
                "event_type": getattr(envelope, "event_type", "event"),
                "payload": getattr(envelope, "payload", {}),
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")

        ts = int(time.time()) if timestamp is None else timestamp
        signature = sign_payload(self._signing_secret, raw_body, ts)
        headers = {
            "Content-Type": "application/json",
            "X-Event-Id": envelope.event_id,
            "X-Timestamp": str(ts),
            "X-Signature": signature,
        }

        last_status: Optional[int] = None
        last_reason = "delivery_failed"

        for attempt_num in range(1, self._max_attempts + 1):
            try:
                status_code, _ = self._sender.send(url, raw_body, headers)
                last_status = status_code
                if 200 <= status_code < 300:
                    self._seen_event_ids.add(envelope.event_id)
                    self._record_audit(
                        "webhook_dispatcher",
                        "webhook.deliver",
                        resource,
                        court,
                        "allow",
                        request_id,
                        f"status_{status_code}",
                    )
                    return WebhookDeliveryResult(
                        delivered=True,
                        dead_lettered=False,
                        attempts=attempt_num,
                        last_status_code=status_code,
                        reason="delivered",
                    )
                last_reason = f"http_{status_code}"
            except Exception as exc:
                last_reason = type(exc).__name__

            if attempt_num < self._max_attempts:
                delay = RETRY_BACKOFF_SECONDS[
                    min(attempt_num - 1, len(RETRY_BACKOFF_SECONDS) - 1)
                ]
                sleep_fn(float(delay))

        fields = getattr(DeliveryAttempt, "__dataclass_fields__", {})
        attempt_kwargs = {}
        if "event_id" in fields:
            attempt_kwargs["event_id"] = envelope.event_id
        if "attempt_number" in fields:
            attempt_kwargs["attempt_number"] = self._max_attempts
        if "status" in fields:
            attempt_kwargs["status"] = "dead_letter"
        if "error" in fields:
            attempt_kwargs["error"] = last_reason

        attempt_record = DeliveryAttempt(**attempt_kwargs) if fields else None
        if self._dead_letter_handler is not None and attempt_record is not None:
            self._dead_letter_handler(envelope, attempt_record)

        self._seen_event_ids.add(envelope.event_id)
        self._record_audit(
            "webhook_dispatcher",
            "webhook.dlq",
            resource,
            court,
            "deny",
            request_id,
            last_reason,
        )
        return WebhookDeliveryResult(
            delivered=False,
            dead_lettered=True,
            attempts=self._max_attempts,
            last_status_code=last_status,
            reason=last_reason,
        )
