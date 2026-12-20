"""Request tracking and fail-closed data erasure workflow."""

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.config import DB_PATH, REQUEST_DB_PATH, resolve_data_path
from backend.services.identity_service import resolve_identity
from backend.services.lineage_service import find_user_lineage
from backend.services.retention_service import classify_record


class RequestNotFoundError(LookupError):
    """Raised when an erasure request does not exist."""


class RequestConflictError(ValueError):
    """Raised when a request transition or idempotency key is invalid."""


_EMAIL_RE = re.compile(r"(?i)(?<![\w.+-])[^@\s]+@[^@\s]+\.[^@\s]+")
_PHONE_RE = re.compile(r"(?<!\d)\+?\d[\d ()-]{8,}\d(?!\d)")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_reason(reason: str | None) -> str | None:
    if not reason:
        return reason
    sanitized = _EMAIL_RE.sub("[REDACTED]", reason)

    def redact_phone(match: re.Match[str]) -> str:
        digits = sum(character.isdigit() for character in match.group())
        return "[REDACTED]" if digits >= 10 else match.group()

    return _PHONE_RE.sub(redact_phone, sanitized)


def get_data_connection() -> sqlite3.Connection:
    """Open the configured data database with foreign keys enforced."""
    database_path = resolve_data_path(DB_PATH)
    if not database_path.is_file():
        raise FileNotFoundError("Configured data database is unavailable.")
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        connection.close()
        raise RuntimeError("SQLite foreign-key enforcement is unavailable.")
    return connection


def _request_connection() -> sqlite3.Connection:
    request_path = resolve_data_path(REQUEST_DB_PATH)
    connection = sqlite3.connect(request_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS erasure_requests (
            request_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            requested_at TEXT NOT NULL,
            requested_by TEXT NOT NULL,
            reason TEXT,
            status TEXT NOT NULL,
            match_type TEXT NOT NULL,
            idempotency_key TEXT UNIQUE,
            preview_json TEXT,
            authorization_json TEXT,
            execution_started_at TEXT,
            completed_at TEXT,
            results_json TEXT,
            verification_json TEXT
        )
        """
    )
    connection.commit()
    return connection


def _decode_json(value: str | None) -> Any:
    return json.loads(value) if value else None


def _request_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "request_id": row["request_id"],
        "user_id": row["user_id"],
        "requested_at": row["requested_at"],
        "requested_by": row["requested_by"],
        "reason": row["reason"],
        "status": row["status"],
        "match_type": row["match_type"],
        "preview": _decode_json(row["preview_json"]),
        "authorization": _decode_json(row["authorization_json"]),
        "execution_started_at": row["execution_started_at"],
        "completed_at": row["completed_at"],
        "per_location_results": _decode_json(row["results_json"]),
        "verification": _decode_json(row["verification_json"]),
    }


def create_erasure_request(
    identity: dict[str, str],
    requested_by: str,
    reason: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create a request without modifying the data being erased."""
    data_connection = get_data_connection()
    try:
        resolution = resolve_identity(identity, data_connection)
    finally:
        data_connection.close()

    if resolution["status"] in {"NOT_FOUND", "AMBIGUOUS"}:
        return {
            "status": resolution["status"],
            "match_type": resolution["match_type"],
            "confidence": resolution["confidence"],
            "evidence": resolution["evidence"],
        }
    if resolution["status"] != "MATCHED":
        raise RuntimeError("Identity could not be resolved safely.")

    connection = _request_connection()
    try:
        if idempotency_key:
            existing = connection.execute(
                "SELECT * FROM erasure_requests WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                if existing["user_id"] != resolution["user_id"]:
                    raise RequestConflictError(
                        "Idempotency key was already used for a different identity."
                    )
                return _request_to_dict(existing)

        request_id = str(uuid.uuid4())
        requested_at = _now()
        connection.execute(
            """
            INSERT INTO erasure_requests (
                request_id, user_id, requested_at, requested_by, reason,
                status, match_type, idempotency_key
            ) VALUES (?, ?, ?, ?, ?, 'REQUESTED', ?, ?)
            """,
            (
                request_id,
                resolution["user_id"],
                requested_at,
                requested_by,
                _sanitize_reason(reason),
                resolution["match_type"],
                idempotency_key,
            ),
        )
        connection.commit()
        row = connection.execute(
            "SELECT * FROM erasure_requests WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        return _request_to_dict(row)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_erasure_request(request_id: str) -> dict[str, Any]:
    connection = _request_connection()
    try:
        row = connection.execute(
            "SELECT * FROM erasure_requests WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            raise RequestNotFoundError("Erasure request not found.")
        return _request_to_dict(row)
    finally:
        connection.close()


def preview_erasure_request(request_id: str) -> dict[str, Any]:
    """Build a non-mutating inventory and attach current retention decisions."""
    connection = _request_connection()
    try:
        row = connection.execute(
            "SELECT * FROM erasure_requests WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            raise RequestNotFoundError("Erasure request not found.")
        if row["status"] not in {"REQUESTED", "PREVIEWED"}:
            raise RequestConflictError(
                "A preview cannot be changed after authorization or execution."
            )

        lineage = find_user_lineage({"user_id": row["user_id"]})
        locations = []
        for item in lineage["lineage"]:
            decision = classify_record(item["record_type"], item)
            locations.append({
                **item,
                "retention_decision": decision["decision"],
                "retention_reason": decision["reason"],
            })
        preview = {
            "generated_at": _now(),
            "identity_status": lineage["status"],
            "match_type": lineage["match_type"],
            "confidence": lineage["confidence"],
            "evidence": lineage.get("evidence", []),
            "locations": locations,
            "failures": lineage["failures"],
            "execution_allowed": False,
            "policy_status": (
                "REVIEW_REQUIRED"
                if lineage["failures"] or any(
                    item["retention_decision"] == "REVIEW_REQUIRED"
                    for item in locations
                )
                else "POLICY_REQUIRES_EXECUTION_ADAPTER"
            ),
        }
        status = "PREVIEWED"
        connection.execute(
            """
            UPDATE erasure_requests
            SET status = ?, match_type = ?, preview_json = ?
            WHERE request_id = ?
            """,
            (
                status,
                lineage["match_type"],
                json.dumps(preview, separators=(",", ":")),
                request_id,
            ),
        )
        connection.commit()
        return {
            "request_id": request_id,
            "status": status,
            "preview": preview,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def authorize_and_execute(
    request_id: str,
    authorized_by: str,
    confirm_request_id: str,
) -> dict[str, Any]:
    """Record explicit authorization, then fail closed without approved policy."""
    if confirm_request_id != request_id:
        raise RequestConflictError(
            "Confirmation must exactly match the erasure request ID."
        )

    connection = _request_connection()
    try:
        row = connection.execute(
            "SELECT * FROM erasure_requests WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if row is None:
            raise RequestNotFoundError("Erasure request not found.")
        if row["status"] != "PREVIEWED":
            if row["status"] in {"REVIEW_REQUIRED", "EXECUTION_BLOCKED"}:
                return _request_to_dict(row)
            raise RequestConflictError(
                "A current preview is required before authorization."
            )

        authorization = {
            "authorized_at": _now(),
            "authorized_by": authorized_by,
            "confirmation": "REQUEST_ID_MATCHED",
        }
        preview = _decode_json(row["preview_json"]) or {}
        requires_review = (
            preview.get("policy_status") == "REVIEW_REQUIRED"
            or bool(preview.get("failures"))
            or any(
                item.get("retention_decision") == "REVIEW_REQUIRED"
                for item in preview.get("locations", [])
            )
        )
        next_status = "REVIEW_REQUIRED" if requires_review else "EXECUTION_BLOCKED"
        results = [
            {
                "location": item.get("location", "unknown"),
                "status": "NOT_APPLICABLE",
                "reason": (
                    "No data was changed: retention policy approval is required."
                    if requires_review
                    else "No validated execution adapter is configured."
                ),
            }
            for item in preview.get("locations", [])
        ]
        if preview.get("failures"):
            results.extend({
                "location": item["location"],
                "status": "FAILED",
                "reason": item["error"],
            } for item in preview["failures"])
        connection.execute(
            """
            UPDATE erasure_requests
            SET status = ?, authorization_json = ?, results_json = ?
            WHERE request_id = ?
            """,
            (
                next_status,
                json.dumps(authorization, separators=(",", ":")),
                json.dumps(results, separators=(",", ":")),
                request_id,
            ),
        )
        connection.commit()
        updated = connection.execute(
            "SELECT * FROM erasure_requests WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        return _request_to_dict(updated)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def verify_erasure_request(request_id: str) -> dict[str, Any]:
    """Verify only requests that reached an execution-complete state."""
    request = get_erasure_request(request_id)
    if request["status"] != "EXECUTED":
        raise RequestConflictError(
            "Verification is available only after a completed execution."
        )

    lineage = find_user_lineage({"user_id": request["user_id"]})
    locations = []
    for location in request["preview"]["locations"]:
        still_present = any(
            item["location"] == location["location"]
            for item in lineage["lineage"]
        )
        locations.append({
            "location": location["location"],
            "status": (
                "PARTIAL" if still_present or lineage["failures"] else "VERIFIED"
            ),
            "records_remaining": next(
                (
                    item["records_found"]
                    for item in lineage["lineage"]
                    if item["location"] == location["location"]
                ),
                0,
            ),
        })
    overall = (
        "FAILED" if lineage["status"] == "FAILED"
        else "PARTIAL" if any(item["status"] != "VERIFIED" for item in locations)
        else "VERIFIED"
    )
    verification = {
        "verified_at": _now(),
        "status": overall,
        "locations": locations,
        "failures": lineage["failures"],
        "evidence": {
            "remaining_locations": len(lineage["lineage"]),
            "scan_failures": len(lineage["failures"]),
        },
    }
    connection = _request_connection()
    try:
        connection.execute(
            "UPDATE erasure_requests SET status = ?, verification_json = ?, "
            "completed_at = ? WHERE request_id = ?",
            (overall, json.dumps(verification), verification["verified_at"], request_id),
        )
        connection.commit()
    finally:
        connection.close()
    return {"request_id": request_id, "verification": verification}


def get_erasure_certificate(request_id: str) -> dict[str, Any]:
    """Return a certificate only when real verification evidence exists."""
    request = get_erasure_request(request_id)
    verification = request.get("verification")
    if not verification:
        raise RequestConflictError(
            "No certificate is available until verification has completed."
        )
    return {
        "request_id": request_id,
        "requested_at": request["requested_at"],
        "completed_at": request["completed_at"],
        "status": verification["status"],
        "storage_locations": [
            item["location"] for item in verification["locations"]
        ],
        "per_location_verification": verification["locations"],
        "retention_exceptions": [
            item for item in request.get("preview", {}).get("locations", [])
            if item.get("retention_decision") in {"RETAIN", "REVIEW_REQUIRED"}
        ],
        "verification_evidence": verification["evidence"],
    }


def execute_complete_erasure(user_id: str) -> dict[str, Any]:
    """Compatibility shim: legacy calls now create a request, never erase."""
    return create_erasure_request(
        {"user_id": user_id},
        requested_by="legacy-client",
        reason="Legacy erasure endpoint; execution is not implicit.",
    )
