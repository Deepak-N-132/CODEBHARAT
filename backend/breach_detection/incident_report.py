import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .breach_service import generate_breach_report_with_metadata


BASE_DIR = Path(__file__).resolve().parent
REPORT_FILE = BASE_DIR / "incident_report.json"
VALID_STATUSES = {"OPEN", "INVESTIGATING", "RESOLVED"}


class IncidentReportError(RuntimeError):
    pass


class IncidentNotFoundError(LookupError):
    pass


class InvalidIncidentStatusError(ValueError):
    pass


def _read_report(report_file):
    if not report_file.exists():
        return {
            "report_generated_at": None,
            "total_incidents": 0,
            "incidents": [],
        }

    try:
        with open(report_file, "r", encoding="utf-8") as file:
            report = json.load(file)
    except (json.JSONDecodeError, OSError) as error:
        raise IncidentReportError(
            "Existing incident report could not be read. "
            "Original file was not overwritten."
        ) from error

    if not isinstance(report, dict) or not isinstance(
        report.get("incidents"), list
    ):
        raise IncidentReportError(
            "Existing incident report has an invalid format. "
            "Original file was not overwritten."
        )

    return report


def load_existing_incidents(report_file=None):
    report_file = Path(report_file or REPORT_FILE)
    report = _read_report(report_file)
    existing = {}

    for incident in report["incidents"]:
        if not isinstance(incident, dict):
            raise IncidentReportError(
                "Existing incident report contains an invalid incident."
            )

        incident_id = incident.get("incident_id")

        if not incident_id:
            raise IncidentReportError(
                "Existing report contains a legacy incident without an "
                "incident_id. Verify and migrate it before regenerating."
            )

        if incident_id in existing:
            raise IncidentReportError(
                "Existing incident report contains duplicate incident IDs."
            )

        existing[incident_id] = incident

    return existing


@contextmanager
def _lock_report(report_file):
    lock_file = report_file.with_name(report_file.name + ".lock")

    with open(lock_file, "a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0, os.SEEK_END)
            if lock.tell() == 0:
                lock.write(b"\0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _write_report(report, report_file):
    temporary_file = report_file.with_suffix(".tmp")

    try:
        with open(temporary_file, "w", encoding="utf-8") as file:
            json.dump(report, file, indent=4)

        temporary_file.replace(report_file)
    except OSError:
        if temporary_file.exists():
            temporary_file.unlink()
        raise


def save_incident_report():
    with _lock_report(REPORT_FILE):
        existing_incidents = load_existing_incidents(REPORT_FILE)
        generated = generate_breach_report_with_metadata()
        updated_incidents = []

        for incident in generated.incidents:
            incident_id = incident["incident_id"]
            previous = existing_incidents.get(incident_id, {})
            previous_status = previous.get("status", "OPEN")

            if not isinstance(previous_status, str):
                raise IncidentReportError(
                    f"Incident {incident_id} has an invalid status."
                )

            previous_status = previous_status.upper()
            if previous_status not in VALID_STATUSES:
                raise IncidentReportError(
                    f"Incident {incident_id} has an unsupported status."
                )

            status_history = previous.get("status_history", [])
            if not isinstance(status_history, list):
                raise IncidentReportError(
                    f"Incident {incident_id} has invalid status history."
                )

            updated_incidents.append({
                **incident,
                "status": previous_status,
                "status_history": status_history,
            })

        report = {
            "report_generated_at": datetime.now(timezone.utc).isoformat(),
            "total_incidents": len(updated_incidents),
            "malformed_log_lines": generated.malformed_log_lines,
            "log_file": str(generated.log_file),
            "incidents": updated_incidents,
        }
        _write_report(report, REPORT_FILE)

    print("Incident report generated.")
    print("Total incidents:", len(updated_incidents))
    print("Malformed log lines:", generated.malformed_log_lines)

    for incident in updated_incidents:
        print(
            incident["incident_id"],
            incident["staff_id"],
            incident["status"],
        )

    return report


def update_incident_status(
    incident_id,
    new_status,
    changed_by,
    reason=None,
    report_file=None,
):
    report_file = Path(report_file or REPORT_FILE)

    if not isinstance(new_status, str):
        raise InvalidIncidentStatusError(
            "Status must be OPEN, INVESTIGATING or RESOLVED."
        )

    new_status = new_status.strip().upper()
    if new_status not in VALID_STATUSES:
        raise InvalidIncidentStatusError(
            "Status must be OPEN, INVESTIGATING or RESOLVED."
        )

    if not isinstance(changed_by, str) or not changed_by.strip():
        raise ValueError("changed_by must identify the person making the change.")

    with _lock_report(report_file):
        report = _read_report(report_file)

        for incident in report["incidents"]:
            if not isinstance(incident, dict):
                raise IncidentReportError(
                    "Incident report contains an invalid incident."
                )

            if incident.get("incident_id") != incident_id:
                continue

            old_status = incident.get("status", "OPEN")
            if not isinstance(old_status, str):
                raise IncidentReportError(
                    f"Incident {incident_id} has an invalid status."
                )

            old_status = old_status.upper()
            if old_status not in VALID_STATUSES:
                raise IncidentReportError(
                    f"Incident {incident_id} has an unsupported status."
                )

            history = incident.get("status_history", [])
            if not isinstance(history, list):
                raise IncidentReportError(
                    f"Incident {incident_id} has invalid status history."
                )

            if old_status != new_status:
                change = {
                    "old_status": old_status,
                    "new_status": new_status,
                    "changed_at": datetime.now(timezone.utc).isoformat(),
                    "changed_by": changed_by.strip(),
                }
                if reason is not None:
                    change["reason"] = reason
                history.append(change)

            incident["status"] = new_status
            incident["status_history"] = history
            _write_report(report, report_file)
            return incident

    raise IncidentNotFoundError(f"Incident {incident_id} was not found.")


if __name__ == "__main__":
    save_incident_report()
