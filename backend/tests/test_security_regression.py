from pathlib import Path

from court_transcription.audit_sink import AuditEvent, FileAuditSink
from court_transcription.eventing import EventEnvelope


def test_audit_sink_appends_jsonl(tmp_path: Path) -> None:
    log_file = tmp_path / "audit.jsonl"
    sink = FileAuditSink(log_file)

    sink.write(
        AuditEvent(
            actor="svc_client_1",
            action="webhook.deliver",
            resource="tr_001",
            court="colombo_mc",
            outcome="allow",
            request_id="req_001",
        )
    )
    sink.write(
        AuditEvent(
            actor="svc_client_1",
            action="webhook.deliver",
            resource="tr_002",
            court="colombo_mc",
            outcome="deny",
            request_id="req_002",
            reason="invalid_signature",
        )
    )

    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2


def test_event_envelope_generates_unique_id() -> None:
    e1 = EventEnvelope(
        event_type="transcription.staged",
        resource_id="tr_001",
        court_id="colombo_mc",
        version=1,
        state="staged",
        correlation_id="req_001",
    )
    e2 = EventEnvelope(
        event_type="transcription.staged",
        resource_id="tr_001",
        court_id="colombo_mc",
        version=1,
        state="staged",
        correlation_id="req_001",
    )
    assert e1.event_id.startswith("evt_")
    assert e1.event_id != e2.event_id
