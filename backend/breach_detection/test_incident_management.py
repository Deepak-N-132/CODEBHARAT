import json
from datetime import datetime

import pytest

from backend.breach_detection import breach_service
from backend.breach_detection.breach_service import BreachReportResult
from backend.breach_detection.incident_report import (
    IncidentNotFoundError,
    IncidentReportError,
    InvalidIncidentStatusError,
    save_incident_report,
    update_incident_status,
)


def _incident(incident_id, status="OPEN", staff_id="staff_9"):
    return {
        "incident_id": incident_id,
        "staff_id": staff_id,
        "activity": "Large bulk data export",
        "table": "users",
        "risk_level": "HIGH",
        "records_accessed": 500,
        "status": status,
        "status_history": [],
    }


def _write_report(path, incidents):
    path.write_text(
        json.dumps({"total_incidents": len(incidents), "incidents": incidents}),
        encoding="utf-8",
    )


def test_status_update_targets_incident_id_and_records_audit(tmp_path):
    report_file = tmp_path / "incident_report.json"
    _write_report(
        report_file,
        [_incident("incident-a"), _incident("incident-b")],
    )

    updated = update_incident_status(
        "incident-b",
        " resolved ",
        changed_by="analyst@example.test",
        reason="Investigation complete",
        report_file=report_file,
    )
    incidents = json.loads(report_file.read_text(encoding="utf-8"))["incidents"]

    assert updated["status"] == "RESOLVED"
    assert incidents[0]["status"] == "OPEN"
    assert incidents[1]["status_history"] == [
        {
            "old_status": "OPEN",
            "new_status": "RESOLVED",
            "changed_at": updated["status_history"][0]["changed_at"],
            "changed_by": "analyst@example.test",
            "reason": "Investigation complete",
        }
    ]
    assert datetime.fromisoformat(
        incidents[1]["status_history"][0]["changed_at"]
    ).utcoffset().total_seconds() == 0


def test_status_update_rejects_invalid_status_and_unknown_incident(tmp_path):
    report_file = tmp_path / "incident_report.json"
    _write_report(report_file, [_incident("known")])

    with pytest.raises(InvalidIncidentStatusError):
        update_incident_status(
            "known", "CLOSED", "analyst", report_file=report_file
        )

    with pytest.raises(IncidentNotFoundError):
        update_incident_status(
            "unknown", "RESOLVED", "analyst", report_file=report_file
        )


def test_report_regeneration_preserves_resolved_status_and_history(
    tmp_path, monkeypatch
):
    report_file = tmp_path / "incident_report.json"
    existing = _incident("incident-a", status="RESOLVED")
    existing["status_history"] = [
        {"old_status": "OPEN", "new_status": "RESOLVED"}
    ]
    _write_report(report_file, [existing])

    monkeypatch.setattr(
        "backend.breach_detection.incident_report.REPORT_FILE",
        report_file,
    )
    monkeypatch.setattr(
        "backend.breach_detection.incident_report.generate_breach_report_with_metadata",
        lambda: BreachReportResult(
            incidents=[_incident("incident-a")],
            malformed_log_lines=3,
            log_file=tmp_path / "access.log",
        ),
    )

    report = save_incident_report()

    assert report["incidents"][0]["status"] == "RESOLVED"
    assert (
        report["incidents"][0]["status_history"]
        == existing["status_history"]
    )
    assert report["malformed_log_lines"] == 3


def test_legacy_incident_without_id_blocks_regeneration(tmp_path, monkeypatch):
    report_file = tmp_path / "incident_report.json"
    legacy = {"staff_id": "staff_9", "status": "RESOLVED"}
    _write_report(report_file, [legacy])

    monkeypatch.setattr(
        "backend.breach_detection.incident_report.REPORT_FILE",
        report_file,
    )
    monkeypatch.setattr(
        "backend.breach_detection.incident_report.generate_breach_report_with_metadata",
        lambda: pytest.fail("The generator must not run for legacy incidents."),
    )

    with pytest.raises(IncidentReportError, match="legacy incident"):
        save_incident_report()

    assert json.loads(report_file.read_text(encoding="utf-8"))["incidents"] == [
        legacy
    ]


def test_repeated_high_risk_event_is_deduplicated(monkeypatch):
    monkeypatch.setattr(
        breach_service,
        "map_exposure",
        lambda table: {
            "affected_count": 1,
            "affected_user_ids": [1],
            "exposed_fields": ["email"],
            "exposure_scope": "ENTIRE_TABLE",
            "scope_note": "Potential table-level exposure only.",
        },
    )
    record = {
        "staff_id": "staff_9",
        "method": "GET",
        "endpoint": "/api/admin/export?table=users",
        "rows": 500,
        "timestamp": None,
        "event_id": "same-event",
    }

    incidents = breach_service._build_incidents([record, record.copy()])
    repeated_scan = breach_service._build_incidents([record])

    assert len(incidents) == 1
    assert incidents[0]["incident_id"] == repeated_scan[0]["incident_id"]
    assert incidents[0]["exposure_scope"] == "ENTIRE_TABLE"
