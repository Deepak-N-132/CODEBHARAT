"""Unified HMAC-SHA256 tamper-evident hash-chained audit service."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.config import GOVERNANCE_DB_PATH, get_audit_hmac_key, resolve_data_path

_SENSITIVE_KEY_RE = re.compile(r"(password|secret|token|authorization|cookie|api_?key)", re.I)
_EMAIL_RE = re.compile(r"(?i)(?<![\w.+-])[^@\s]+@[^@\s]+\.[^@\s]+")
_PHONE_RE = re.compile(r"(?<!\d)\+?\d[\d ()-]{8,}\d(?!\d)")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def minimize_value(value: Any) -> Any:
    """Strip secrets, tokens, emails, and raw phone numbers from audit metadata."""
    if isinstance(value, dict):
        cleaned = {}
        for k, v in value.items():
            if _SENSITIVE_KEY_RE.search(str(k)):
                cleaned[str(k)] = "[REDACTED]"
            else:
                cleaned[str(k)] = minimize_value(v)
        return cleaned
    if isinstance(value, list):
        return [minimize_value(item) for item in value[:50]]
    if isinstance(value, str):
        text = _EMAIL_RE.sub("[REDACTED_EMAIL]", value)
        text = _PHONE_RE.sub(
            lambda m: "[REDACTED_PHONE]" if sum(ch.isdigit() for ch in m.group()) >= 10 else m.group(),
            text,
        )
        return text[:400]
    return value


class AuditService:
    """Append-only SQLite audit log protected with HMAC-SHA256 hash chaining."""

    def __init__(self, db_path=None):
        self.db_path = db_path or GOVERNANCE_DB_PATH
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        safe_path = resolve_data_path(self.db_path)
        safe_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(safe_path, timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS unified_audit_events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    subject_id TEXT,
                    purpose TEXT,
                    resource TEXT NOT NULL,
                    action TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    session_id TEXT,
                    correlation_id TEXT,
                    metadata_json TEXT NOT NULL,
                    previous_hash TEXT,
                    event_hash TEXT UNIQUE NOT NULL,
                    signature_algo TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_tamper_backup (
                    event_id TEXT PRIMARY KEY,
                    original_outcome TEXT NOT NULL,
                    original_metadata_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS ix_audit_type ON unified_audit_events(event_type)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS ix_audit_subject ON unified_audit_events(subject_id)"
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _canonical_payload(row: dict[str, Any]) -> bytes:
        payload = {
            "event_id": row["event_id"],
            "event_type": row["event_type"],
            "occurred_at": row["occurred_at"],
            "actor_id": row["actor_id"],
            "subject_id": row["subject_id"],
            "purpose": row["purpose"],
            "resource": row["resource"],
            "action": row["action"],
            "outcome": row["outcome"],
            "session_id": row["session_id"],
            "correlation_id": row["correlation_id"],
            "metadata": json.loads(row["metadata_json"]) if isinstance(row["metadata_json"], str) else row["metadata_json"],
            "previous_hash": row["previous_hash"],
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    @classmethod
    def compute_hmac_hash(cls, row: dict[str, Any], key: bytes | None = None) -> str:
        hmac_key = key if key is not None else get_audit_hmac_key()
        return hmac.new(hmac_key, cls._canonical_payload(row), hashlib.sha256).hexdigest()

    def record_event(
        self,
        *,
        event_type: str,
        actor_id: str,
        resource: str,
        action: str,
        outcome: str,
        subject_id: str | None = None,
        purpose: str | None = None,
        session_id: str | None = None,
        correlation_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        occurred_at: str | None = None,
    ) -> dict[str, Any]:
        event_id = str(uuid.uuid4())
        ts = occurred_at or utc_now_iso()
        corr = correlation_id or str(uuid.uuid4())
        safe_meta = minimize_value(metadata or {})
        meta_json = json.dumps(safe_meta, sort_keys=True, separators=(",", ":"))

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            prev = conn.execute(
                "SELECT event_hash FROM unified_audit_events ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            previous_hash = prev["event_hash"] if prev else None
            row_data = {
                "event_id": event_id,
                "event_type": event_type,
                "occurred_at": ts,
                "actor_id": actor_id,
                "subject_id": subject_id,
                "purpose": purpose,
                "resource": resource,
                "action": action,
                "outcome": outcome,
                "session_id": session_id,
                "correlation_id": corr,
                "metadata_json": meta_json,
                "previous_hash": previous_hash,
            }
            event_hash = self.compute_hmac_hash(row_data)
            conn.execute(
                """
                INSERT INTO unified_audit_events (
                    event_id, event_type, occurred_at, actor_id, subject_id, purpose,
                    resource, action, outcome, session_id, correlation_id,
                    metadata_json, previous_hash, event_hash, signature_algo
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'HMAC-SHA256')
                """,
                (
                    event_id, event_type, ts, actor_id, subject_id, purpose,
                    resource, action, outcome, session_id, corr,
                    meta_json, previous_hash, event_hash,
                ),
            )
            conn.commit()
            return {
                **row_data,
                "metadata": safe_meta,
                "event_hash": event_hash,
                "signature_algo": "HMAC-SHA256",
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_events(
        self,
        *,
        event_type: str | None = None,
        subject_id: str | None = None,
        outcome: str | None = None,
        search: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if event_type and event_type != "ALL":
            clauses.append("event_type = ?")
            params.append(event_type)
        if subject_id:
            clauses.append("subject_id = ?")
            params.append(subject_id)
        if outcome and outcome != "ALL":
            clauses.append("outcome = ?")
            params.append(outcome)
        if search:
            like = f"%{search.strip()}%"
            clauses.append(
                "(event_id LIKE ? OR actor_id LIKE ? OR action LIKE ? OR resource LIKE ? OR COALESCE(subject_id,'') LIKE ? OR COALESCE(purpose,'') LIKE ?)"
            )
            params.extend([like, like, like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM unified_audit_events {where_sql} ORDER BY seq DESC LIMIT ?"
        params.append(max(1, min(limit, 1000)))

        conn = self._connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            results = []
            for row in rows:
                d = dict(row)
                d["metadata"] = json.loads(d.pop("metadata_json", "{}"))
                results.append(d)
            return results
        finally:
            conn.close()

    def count_events(self) -> int:
        conn = self._connect()
        try:
            return int(conn.execute("SELECT COUNT(*) FROM unified_audit_events").fetchone()[0])
        finally:
            conn.close()

    def verify_chain(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM unified_audit_events ORDER BY seq ASC"
            ).fetchall()
        finally:
            conn.close()

        expected_prev: str | None = None
        verified_count = 0
        tampered: list[dict[str, Any]] = []
        key = get_audit_hmac_key()

        for row in rows:
            d = dict(row)
            if d["previous_hash"] != expected_prev:
                tampered.append({
                    "seq": d["seq"],
                    "event_id": d["event_id"],
                    "reason": "CHAIN_LINK_BROKEN",
                    "expected_previous_hash": expected_prev,
                    "actual_previous_hash": d["previous_hash"],
                })
            expected_hash = self.compute_hmac_hash(d, key=key)
            if not hmac.compare_digest(expected_hash, d["event_hash"]):
                tampered.append({
                    "seq": d["seq"],
                    "event_id": d["event_id"],
                    "reason": "HMAC_SIGNATURE_MISMATCH",
                    "expected_hash": expected_hash[:16] + "...",
                    "stored_hash": d["event_hash"][:16] + "...",
                })
            if not tampered or tampered[-1]["event_id"] != d["event_id"]:
                verified_count += 1
            expected_prev = d["event_hash"]

        return {
            "valid": len(tampered) == 0,
            "algorithm": "HMAC-SHA256",
            "total_events": len(rows),
            "verified_events": verified_count,
            "tampered_events": tampered,
            "latest_hash": expected_prev,
            "checked_at": utc_now_iso(),
        }

    def simulate_demo_tamper(self) -> dict[str, Any]:
        """Controlled test: mutates a synthetic probe event to prove tamper detection works."""
        conn = self._connect()
        try:
            probe = conn.execute(
                "SELECT * FROM unified_audit_events WHERE event_type = 'AUDIT_INTEGRITY_PROBE' ORDER BY seq DESC LIMIT 1"
            ).fetchone()
        finally:
            conn.close()

        if probe is None:
            self.record_event(
                event_type="AUDIT_INTEGRITY_PROBE",
                actor_id="system",
                resource="audit:probe",
                action="CREATE_INTEGRITY_TEST_EVENT",
                outcome="SUCCESS",
                metadata={"note": "Synthetic test record for tamper-detection verification"},
            )
            conn = self._connect()
            try:
                probe = conn.execute(
                    "SELECT * FROM unified_audit_events WHERE event_type = 'AUDIT_INTEGRITY_PROBE' ORDER BY seq DESC LIMIT 1"
                ).fetchone()
            finally:
                conn.close()

        assert probe is not None
        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT OR IGNORE INTO audit_tamper_backup (event_id, original_outcome, original_metadata_json)
                VALUES (?, ?, ?)
                """,
                (probe["event_id"], probe["outcome"], probe["metadata_json"]),
            )
            conn.execute(
                "UPDATE unified_audit_events SET outcome = 'TAMPERED_TEST', metadata_json = ? WHERE event_id = ?",
                (json.dumps({"note": "UNAUTHORISED_MODIFICATION_SIMULATION"}), probe["event_id"]),
            )
            conn.commit()
            return {"tampered_event_id": probe["event_id"], "verification": self.verify_chain()}
        finally:
            conn.close()

    def restore_demo_tamper(self) -> dict[str, Any]:
        """Restore synthetic probe event(s) after a tamper detection demonstration."""
        conn = self._connect()
        try:
            backups = conn.execute("SELECT * FROM audit_tamper_backup").fetchall()
            restored = 0
            for b in backups:
                conn.execute(
                    "UPDATE unified_audit_events SET outcome = ?, metadata_json = ? WHERE event_id = ?",
                    (b["original_outcome"], b["original_metadata_json"], b["event_id"]),
                )
                restored += 1
            conn.execute("DELETE FROM audit_tamper_backup")
            conn.commit()
            return {"restored_events": restored, "verification": self.verify_chain()}
        finally:
            conn.close()
