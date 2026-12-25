from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from court_transcription.audit_sink import FileAuditSink
from court_transcription.eventing import EventEnvelope
from court_transcription.webhooks import (
    RETRY_BACKOFF_SECONDS,
    WebhookDispatcher,
    sign_payload,
    verify_signature,
)


@dataclass
class _RecordedCall:
    url: str
    body: bytes
    headers: Dict[str, str]


class _FakeSender:
    def __init__(self, responses: List[object]) -> None:
        self._responses = list(responses)
        self.calls: List[_RecordedCall] = []

    def send(self, url: str, payload: bytes, headers: Dict[str, str]) -> Tuple[int, str]:
        self.calls.append(_RecordedCall(url=url, body=payload, headers=dict(headers)))
        if not self._responses:
            return 200, "ok"
        item = self._responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        status_code, body = item
        return status_code, body


def _make_envelope(event_id: str = "evt_test_001") -> EventEnvelope:
    return EventEnvelope(
        event_id=event_id,
        event_type="transcription.completed",
        resource_id="tr_100",
        court_id="colombo_mc",
        version=1,
        state="completed",
        correlation_id="req_100",
    )


def test_sign_and_verify_signature_valid() -> None:
    secret = "super-secret-key"
    body = b'{"event_id":"evt_1"}'
    ts = 1_700_000_000

    sig = sign_payload(secret, body, ts)
    ok, reason = verify_signature(secret, body, ts, sig, max_age_seconds=300, now_epoch=ts + 120)

    assert ok is True
    assert reason == "ok"


def test_verify_signature_rejects_stale_replay_and_bad_hmac() -> None:
    secret = "super-secret-key"
    body = b'{"event_id":"evt_1"}'
    ts = 1_700_000_000
    sig = sign_payload(secret, body, ts)

    ok_stale, reason_stale = verify_signature(secret, body, ts, sig, max_age_seconds=300, now_epoch=ts + 301)
    assert ok_stale is False
    assert reason_stale == "timestamp_out_of_window"

    ok_bad, reason_bad = verify_signature("wrong-secret", body, ts, sig, max_age_seconds=300, now_epoch=ts + 10)
    assert ok_bad is False
    assert reason_bad == "invalid_signature"


def test_dispatcher_delivers_with_headers_and_deduplicates(tmp_path: Path) -> None:
    audit_path = tmp_path / "audit.jsonl"
    sink = FileAuditSink(audit_path)
    sender = _FakeSender([(200, "accepted")])
    dispatcher = WebhookDispatcher(sender=sender, signing_secret="wh_secret", audit_sink=sink)

    envelope = _make_envelope("evt_dedup_1")
    first = dispatcher.dispatch("https://example.test/hook", envelope, timestamp=1_700_000_000)
    second = dispatcher.dispatch("https://example.test/hook", envelope, timestamp=1_700_000_001)

    assert first.delivered is True
    assert first.attempts == 1
    assert len(sender.calls) == 1

    call = sender.calls[0]
    assert call.headers["X-Event-Id"] == "evt_dedup_1"
    assert call.headers["X-Timestamp"] == "1700000000"
    ok, reason = verify_signature(
        "wh_secret",
        call.body,
        1_700_000_000,
        call.headers["X-Signature"],
        now_epoch=1_700_000_010,
    )
    assert ok is True
    assert reason == "ok"

    assert second.delivered is False
    assert second.dead_lettered is False
    assert second.attempts == 0
    assert second.reason == "duplicate_event_id"
    assert len(sender.calls) == 1

    audit_lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(audit_lines) == 2
    assert json.loads(audit_lines[0])["outcome"] == "allow"
    assert json.loads(audit_lines[1])["reason"] == "duplicate_event_id"


def test_dispatcher_retries_with_backoff_and_sends_to_dlq(tmp_path: Path) -> None:
    audit_path = tmp_path / "dlq_audit.jsonl"
    sink = FileAuditSink(audit_path)
    dlq_events: List[Tuple[str, str]] = []

    sender = _FakeSender([(503, "down")] * 10)
    delays: List[float] = []

    dispatcher = WebhookDispatcher(
        sender=sender,
        signing_secret="wh_secret",
        audit_sink=sink,
        dead_letter_handler=lambda env, attempt: dlq_events.append((env.event_id, attempt.status)),
        max_attempts=3,
    )

    envelope = _make_envelope("evt_dlq_1")
    result = dispatcher.dispatch(
        "https://example.test/hook",
        envelope,
        timestamp=1_700_000_000,
        sleep_fn=delays.append,
    )

    assert result.delivered is False
    assert result.dead_lettered is True
    assert result.attempts == 3
    assert result.last_status_code == 503
    assert delays == [float(RETRY_BACKOFF_SECONDS[0]), float(RETRY_BACKOFF_SECONDS[1])]

    audit_lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(audit_lines) == 1
    dlq_entry = json.loads(audit_lines[0])
    assert dlq_entry["action"] == "webhook.dlq"
    assert dlq_entry["outcome"] == "deny"

