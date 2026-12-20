
import hashlib
from dataclasses import dataclass
from pathlib import Path

from backend.config import LOG_PATH
from .log_parser import scan_access_logs
from .detection_rules import analyse_logs
from .exposure_mapper import map_exposure


# Project root directory
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Access log file path (respects CODEBHARAT_DATA_ROOT via backend.config)
LOG_FILE = LOG_PATH / "access.log"


@dataclass(frozen=True)
class BreachReportResult:
    incidents: list
    malformed_log_lines: int
    log_file: Path


def _build_incidents(records):
    findings = analyse_logs(records)
    incidents = []
    seen_incidents = set()

    for finding in findings:

        if finding["risk_level"] != "HIGH":
            continue

        evidence = finding.get("evidence", {})

        # Generate a stable incident ID from the original event.
        event_id = evidence.get("event_id")

        if not event_id:
            identity = (
                f"{finding['staff_id']}|"
                f"{finding['activity']}|"
                f"{finding['table']}|"
                f"{finding['records_accessed']}"
            )
            event_id = hashlib.sha256(
                identity.encode("utf-8")
            ).hexdigest()

        incident_id = hashlib.sha256(
            f"{event_id}|{finding['activity']}|{finding['table']}".encode(
                "utf-8"
            )
        ).hexdigest()

        # Prevent duplicate incidents during the same scan.
        if incident_id in seen_incidents:
            continue

        seen_incidents.add(incident_id)

        exposure = map_exposure(finding["table"])

        incident = {
            "incident_id": incident_id,
            "staff_id": finding["staff_id"],
            "activity": finding["activity"],
            "table": finding["table"],
            "risk_level": finding["risk_level"],
            "reason": finding["reason"],
            "records_accessed": finding["records_accessed"],
            "affected_count": exposure["affected_count"],
            "exposed_fields": exposure["exposed_fields"],
            "affected_user_ids": exposure["affected_user_ids"],
            "exposure_scope": exposure["exposure_scope"],
            "scope_note": exposure["scope_note"],
            "evidence": evidence,
        }

        incidents.append(incident)

    return incidents


def generate_breach_report_with_metadata():
    scan = scan_access_logs(LOG_FILE)
    return BreachReportResult(
        incidents=_build_incidents(scan.records),
        malformed_log_lines=scan.malformed_lines,
        log_file=scan.source_file,
    )


def generate_breach_report():
    return generate_breach_report_with_metadata().incidents


if __name__ == "__main__":

    result = generate_breach_report_with_metadata()
    reports = result.incidents

    print("\n===== BREACH INCIDENT REPORT =====")
    print("Malformed log lines:", result.malformed_log_lines)

    for report in reports:
        print("\nIncident ID:", report["incident_id"])
        print("Staff ID:", report["staff_id"])
        print("Activity:", report["activity"])
        print("Risk:", report["risk_level"])
        print("Reason:", report["reason"])
        print("Affected users:", report["affected_count"])
        print("Exposed fields:", report["exposed_fields"])
        print("Evidence:", report["evidence"])
