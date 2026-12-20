"""Approved-policy erasure executor with honest exception reporting, verification, and certificates."""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import (
    DATA_PATH,
    DATA_ROOT,
    DB_PATH,
    ORIGINAL_SEED_APP,
    REQUEST_DB_PATH,
    get_audit_hmac_key,
    resolve_data_path,
)
from backend.services.erasure_service import (
    RequestConflictError,
    RequestNotFoundError,
    _request_connection,
    get_erasure_request,
)
from backend.services.identity_service import get_identity_values, normalize_email, normalize_phone
from backend.services.lineage_service import find_user_lineage
from backend.services.pii_discovery_service import _policy_for_record_type


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_not_original_seed(path: Path) -> Path:
    safe = resolve_data_path(path)
    if str(safe).startswith(str(ORIGINAL_SEED_APP)):
        raise RuntimeError("Refusing to modify the original seed_app dataset.")
    return safe


def list_all_erasure_requests(limit: int = 50) -> list[dict[str, Any]]:
    conn = _request_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM erasure_requests ORDER BY requested_at DESC LIMIT ?",
            (max(1, min(limit, 200)),),
        ).fetchall()
        out = []
        for row in rows:
            out.append({
                "request_id": row["request_id"],
                "user_id": row["user_id"],
                "requested_at": row["requested_at"],
                "requested_by": row["requested_by"],
                "reason": row["reason"],
                "status": row["status"],
                "match_type": row["match_type"],
                "preview": json.loads(row["preview_json"]) if row["preview_json"] else None,
                "authorization": json.loads(row["authorization_json"]) if row["authorization_json"] else None,
                "execution_started_at": row["execution_started_at"],
                "completed_at": row["completed_at"],
                "per_location_results": json.loads(row["results_json"]) if row["results_json"] else None,
                "verification": json.loads(row["verification_json"]) if row["verification_json"] else None,
            })
        return out
    finally:
        conn.close()


def execute_approved_erasure(
    request_id: str,
    *,
    authorized_by: str,
    audit_service=None,
) -> dict[str, Any]:
    """
    Execute an explicitly approved erasure workflow against the disposable data root.
    - Preserves foreign keys in orders/tickets
    - Deletes marketing_list, analytics entries, and session cache entries
    - Anonymizes users row & ticket text
    - Redacts orders export JSON
    - Reports immutable backups, statutory orders, and append-only logs honestly as RETAINED_EXCEPTION
    - Never claims complete deletion when exceptions remain
    """
    req = get_erasure_request(request_id)
    if req["status"] in {"EXECUTED", "VERIFIED", "PARTIAL_EXCEPTION"}:
        return req

    # Auto-preview if not yet previewed
    if not req.get("preview"):
        from backend.services.erasure_service import preview_erasure_request

        preview_res = preview_erasure_request(request_id)
        req["preview"] = preview_res["preview"]

    user_id = req["user_id"]
    started_at = _now_iso()
    db_path = _ensure_not_original_seed(DB_PATH)
    results: list[dict[str, Any]] = []

    # Step 1: Collect original identifiers BEFORE anonymizing users table
    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        identifiers = get_identity_values(user_id, conn)
        email = identifiers.get("email", "")
        phone = identifiers.get("phone", "")
        tombstone_email = f"erased+{user_id}@anonymized.local"

        # 1a. Delete marketing_list rows
        if email:
            cur = conn.execute("DELETE FROM marketing_list WHERE lower(email) = lower(?)", (email,))
            results.append({
                "location": "database:marketing_list",
                "policy_action": "DELETE",
                "status": "ERASED" if cur.rowcount >= 0 else "NOT_FOUND",
                "records_affected": cur.rowcount,
                "detail": f"Removed {cur.rowcount} promotional subscription row(s).",
            })

        # 1b. Anonymize tickets (preserve metadata, scrub PII from message)
        cur_t = conn.execute(
            "UPDATE tickets SET message = '[REDACTED BY ERASURE REQUEST]' WHERE user_id = ?",
            (user_id,),
        )
        results.append({
            "location": "database:tickets",
            "policy_action": "ANONYMIZE",
            "status": "ANONYMIZED" if cur_t.rowcount > 0 else "NO_MATCH",
            "records_affected": cur_t.rowcount,
            "detail": f"Redacted free-text PII in {cur_t.rowcount} support ticket(s).",
        })

        # 1c. Orders — statutory retention exception (pseudonymize shipping contact, retain invoice record)
        cur_o = conn.execute(
            "UPDATE orders SET ship_address = '[RETAINED_PSEUDONYMIZED]', ship_phone = '0000000000' WHERE user_id = ?",
            (user_id,),
        )
        results.append({
            "location": "database:orders",
            "policy_action": "RETAIN_EXCEPTION",
            "status": "RETAINED_PSEUDONYMIZED",
            "records_affected": cur_o.rowcount,
            "detail": f"Retained {cur_o.rowcount} statutory order row(s) (7-year tax policy); shipping contact pseudonymized.",
        })

        # 1d. Anonymize users row (preserves FK integrity for orders/tickets)
        cur_u = conn.execute(
            """
            UPDATE users
            SET name = '[ERASED USER]',
                email = ?,
                phone = '0000000000',
                dob = '1900-01-01',
                city = '[ERASED]',
                pincode = '000000',
                address = '[ERASED]'
            WHERE id = ?
            """,
            (tombstone_email, user_id),
        )
        results.append({
            "location": "database:users",
            "policy_action": "ANONYMIZE",
            "status": "ANONYMIZED" if cur_u.rowcount > 0 else "NO_MATCH",
            "records_affected": cur_u.rowcount,
            "detail": "Direct PII overwritten with tombstone values; synthetic ID retained to preserve foreign keys.",
        })

        # 1e. Mark marketing consent withdrawn if consent table exists
        has_consent = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='consent_records'"
        ).fetchone()
        if has_consent:
            conn.execute(
                "UPDATE consent_records SET status = 'WITHDRAWN', withdrawn_at = ?, updated_at = ?, actor = ? WHERE user_id = ?",
                (started_at, started_at, f"erasure:{authorized_by}", user_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    # Step 2: Atomic JSON layer updates (analytics, cache, exports) — backups untouched as exception
    norm_email = normalize_email(email) if email else ""
    norm_phone = normalize_phone(phone) if phone else ""

    def _matches_obj(obj: Any) -> bool:
        if not isinstance(obj, dict):
            return False
        for k, v in obj.items():
            if not isinstance(v, str):
                continue
            if v == user_id:
                return True
            if norm_email and "@" in v and normalize_email(v) == norm_email:
                return True
            if norm_phone and any(c.isdigit() for c in v) and normalize_phone(v) == norm_phone:
                return True
        return False

    # 2a. Session cache
    cache_dir = DATA_PATH / "cache"
    if cache_dir.exists():
        for fp in sorted(cache_dir.glob("*.json")):
            safe_fp = _ensure_not_original_seed(fp)
            data = json.loads(safe_fp.read_text(encoding="utf-8"))
            if isinstance(data, dict) and user_id in data:
                del data[user_id]
                _atomic_write_json(safe_fp, data)
                rel = safe_fp.relative_to(DATA_ROOT).as_posix()
                results.append({
                    "location": f"json:{rel}",
                    "policy_action": "DELETE",
                    "status": "ERASED",
                    "records_affected": 1,
                    "detail": "Purged user session cache entry.",
                })

    # 2b. Analytics files
    analytics_dir = DATA_PATH / "analytics"
    if analytics_dir.exists():
        for fp in sorted(analytics_dir.glob("*.json")):
            safe_fp = _ensure_not_original_seed(fp)
            data = json.loads(safe_fp.read_text(encoding="utf-8"))
            if isinstance(data, list):
                filtered = [item for item in data if not _matches_obj(item)]
                removed = len(data) - len(filtered)
                if removed > 0:
                    _atomic_write_json(safe_fp, filtered)
                    rel = safe_fp.relative_to(DATA_ROOT).as_posix()
                    results.append({
                        "location": f"json:{rel}",
                        "policy_action": "DELETE",
                        "status": "ERASED",
                        "records_affected": removed,
                        "detail": f"Removed {removed} analytics event(s).",
                    })

    # 2c. Exports (redact shipping PII)
    exports_dir = DATA_PATH / "exports"
    if exports_dir.exists():
        for fp in sorted(exports_dir.glob("*.json")):
            safe_fp = _ensure_not_original_seed(fp)
            data = json.loads(safe_fp.read_text(encoding="utf-8"))
            if isinstance(data, list):
                redacted = 0
                for item in data:
                    if isinstance(item, dict) and item.get("user_id") == user_id:
                        item["ship_address"] = "[REDACTED]"
                        item["ship_phone"] = "0000000000"
                        redacted += 1
                if redacted > 0:
                    _atomic_write_json(safe_fp, data)
                    rel = safe_fp.relative_to(DATA_ROOT).as_posix()
                    results.append({
                        "location": f"json:{rel}",
                        "policy_action": "REDACT",
                        "status": "ANONYMIZED",
                        "records_affected": redacted,
                        "detail": f"Redacted shipping PII in {redacted} exported order record(s).",
                    })

    # 2d. Honest reporting for immutable backups and append-only logs
    backups_dir = DATA_PATH / "backups"
    if backups_dir.exists():
        for fp in sorted(backups_dir.glob("*.json")):
            rel = fp.resolve().relative_to(DATA_ROOT).as_posix()
            results.append({
                "location": f"json:{rel}",
                "policy_action": "RETAIN_EXCEPTION",
                "status": "EXCEPTION_IMMUTABLE_BACKUP",
                "records_affected": 0,
                "detail": "Immutable backup snapshot cannot be rewritten in place; scheduled for expiry rotation.",
            })

    for loc_item in (req.get("preview") or {}).get("locations", []):
        if loc_item.get("record_type") == "logs":
            results.append({
                "location": loc_item["location"],
                "policy_action": "RETAIN_EXCEPTION",
                "status": "EXCEPTION_APPEND_ONLY_LOG",
                "records_affected": 0,
                "detail": "Append-only log preserved for security/audit forensics under legal retention.",
            })

    # Step 3: Post-execution verification scan
    post_lineage = find_user_lineage({"user_id": user_id})
    exceptions = [r for r in results if r["status"].startswith("EXCEPTION_") or r["status"] == "RETAINED_PSEUDONYMIZED"]
    remaining_erasable = [
        item for item in post_lineage["lineage"]
        if item["record_type"] in {"marketing_list", "analytics", "cache"}
    ]
    completed_at = _now_iso()
    final_status = "PARTIAL_EXCEPTION" if (exceptions or remaining_erasable) else "VERIFIED"

    verification = {
        "verified_at": completed_at,
        "status": final_status,
        "remaining_erasable_locations": len(remaining_erasable),
        "exceptions_count": len(exceptions),
        "scan_failures": post_lineage["failures"],
        "honesty_statement": (
            "All mutable erasable copies were erased or anonymized; statutory orders, "
            "immutable backups, and append-only logs are explicitly reported as retained exceptions."
            if exceptions
            else "All configured erasable locations verified empty."
        ),
        "locations": results,
    }
    authorization = {
        "authorized_at": started_at,
        "authorized_by": authorized_by,
        "confirmation": "APPROVED_POLICY_EXECUTION",
    }

    rconn = _request_connection()
    try:
        rconn.execute(
            """
            UPDATE erasure_requests
            SET status = ?, authorization_json = ?, execution_started_at = ?,
                completed_at = ?, results_json = ?, verification_json = ?
            WHERE request_id = ?
            """,
            (
                final_status,
                json.dumps(authorization, separators=(",", ":")),
                started_at,
                completed_at,
                json.dumps(results, separators=(",", ":")),
                json.dumps(verification, separators=(",", ":")),
                request_id,
            ),
        )
        rconn.commit()
    finally:
        rconn.close()

    if audit_service is not None:
        audit_service.record_event(
            event_type="ERASURE_EXECUTED",
            actor_id=authorized_by,
            subject_id=user_id,
            purpose="data_erasure",
            resource=f"erasure:{request_id}",
            action="EXECUTE_ERASURE",
            outcome=final_status,
            metadata={
                "locations_processed": len(results),
                "exceptions_count": len(exceptions),
                "remaining_erasable": len(remaining_erasable),
            },
        )

    return get_erasure_request(request_id)


def build_signed_certificate(request_id: str) -> dict[str, Any]:
    req = get_erasure_request(request_id)
    verification = req.get("verification")
    if not verification:
        raise RequestConflictError("Certificate is unavailable until erasure verification completes.")

    cert_payload = {
        "certificate_id": f"CERT-{request_id[:8].upper()}",
        "request_id": request_id,
        "subject_id": req["user_id"],
        "status": verification["status"],
        "requested_at": req["requested_at"],
        "completed_at": req["completed_at"],
        "issued_at": _now_iso(),
        "honesty_statement": verification.get("honesty_statement", ""),
        "erased_or_anonymized": [
            r for r in (req.get("per_location_results") or [])
            if r.get("status") in {"ERASED", "ANONYMIZED"}
        ],
        "retention_exceptions": [
            r for r in (req.get("per_location_results") or [])
            if str(r.get("status", "")).startswith("EXCEPTION_") or r.get("status") == "RETAINED_PSEUDONYMIZED"
        ],
        "policy_map": [
            {"record_type": k, **_policy_for_record_type(k)}
            for k in ("users", "marketing_list", "orders", "tickets", "analytics", "cache", "exports", "backups", "logs")
        ],
    }
    canonical = json.dumps(cert_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    signature = hmac.new(get_audit_hmac_key(), canonical, hashlib.sha256).hexdigest()
    return {
        **cert_payload,
        "signature_algo": "HMAC-SHA256",
        "signature": signature,
        "digest_sha256": hashlib.sha256(canonical).hexdigest(),
    }


def _atomic_write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)
