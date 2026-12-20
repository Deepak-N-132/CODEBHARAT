from datetime import datetime, timezone

import pytest

from backend.breach_detection.detection_rules import detect_suspicious_activity


def _record(endpoint, rows):
    return {
        "staff_id": "staff_9",
        "method": "GET",
        "endpoint": endpoint,
        "rows": rows,
        "timestamp": datetime(2026, 12, 20, tzinfo=timezone.utc),
        "event_id": "event-1",
        "source_file": "access.log",
        "line_number": 12,
    }


@pytest.mark.parametrize(
    ("rows", "expected_risk"),
    [
        (99, None),
        (100, "MEDIUM"),
        (499, "MEDIUM"),
        (500, "HIGH"),
    ],
)
def test_bulk_export_thresholds(rows, expected_risk):
    findings = detect_suspicious_activity(
        _record(f"/api/admin/export?table=users", rows)
    )

    if expected_risk is None:
        assert findings == []
    else:
        assert findings[0]["risk_level"] == expected_risk


def test_unsupported_export_table_is_ignored():
    findings = detect_suspicious_activity(
        _record("/api/admin/export?table=credentials", 500)
    )
from backend.breach_detection.detection_rules import (
    detect_suspicious_activity,
    analyse_logs,
)


def test_high_risk_bulk_export():
    record = {
        "staff_id": "staff_1",
        "endpoint": "/api/admin/export?table=users",
        "rows": 600,
    }

    findings = detect_suspicious_activity(record)

    assert len(findings) == 1
    assert findings[0]["risk_level"] == "HIGH"
    assert findings[0]["activity"] == "Large bulk data export"
    assert findings[0]["records_accessed"] == 600
    assert findings[0]["table"] == "users"


def test_medium_risk_bulk_export():
    record = {
        "staff_id": "staff_2",
        "endpoint": "/api/admin/export?table=orders",
        "rows": 150,
    }

    findings = detect_suspicious_activity(record)

    assert len(findings) == 1
    assert findings[0]["risk_level"] == "MEDIUM"
    assert findings[0]["table"] == "orders"


def test_low_risk_individual_user_access():
    record = {
        "staff_id": "staff_3",
        "endpoint": "/api/users/user_402",
        "rows": 1,
    }

    findings = detect_suspicious_activity(record)

    assert len(findings) == 1
    assert findings[0]["risk_level"] == "LOW"
    assert findings[0]["table"] == "users"


def test_unrelated_endpoint_has_no_findings():
    record = {
        "staff_id": "staff_4",
        "endpoint": "/api/orders/user_402",
        "rows": 5,
    }

    findings = detect_suspicious_activity(record)

    assert findings == []


def test_individual_user_access_is_low_risk_and_carries_evidence():
    finding = detect_suspicious_activity(
        _record("/api/users/123", 1)
    )[0]

    assert finding["risk_level"] == "LOW"
    assert finding["evidence"]["event_id"] == "event-1"
    assert finding["evidence"]["line_number"] == 12
    assert finding["evidence"]["timestamp"].endswith("+00:00")
