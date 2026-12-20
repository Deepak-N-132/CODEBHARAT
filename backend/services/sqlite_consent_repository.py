"""SQLite-backed Consent Repository with versioning, expiry, history, and propagation."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.config import DB_PATH, resolve_data_path
from backend.schemas.consent import ConsentPurpose, ConsentStatus
from backend.services.consent_service import ConsentAuditEvent, ConsentRecord


DEFAULT_PURPOSE_FIELDS: dict[ConsentPurpose, tuple[str, ...]] = {
    ConsentPurpose.MARKETING_SMS: ("phone", "name"),
    ConsentPurpose.ORDER_SERVICE: ("name", "address", "phone"),
    ConsentPurpose.SUPPORT_RESPONSE: ("email", "phone", "name"),
    ConsentPurpose.ANALYTICS: ("city", "pincode"),
}

PURPOSE_DESCRIPTIONS: dict[ConsentPurpose, dict[str, Any]] = {
    ConsentPurpose.MARKETING_SMS: {
        "label": "Marketing SMS & Offers",
        "description": "Promotional campaigns, festive discounts, and SMS alerts.",
        "data_categories": ["contact", "profile"],
        "default_ttl_days": 180,
        "legal_basis": "CONSENT",
        "downstream_systems": ["seed_app.marketing_gateway", "marketing_list"],
    },
    ConsentPurpose.ORDER_SERVICE: {
        "label": "Order Processing & Delivery",
        "description": "Essential fulfillment, shipping address, and delivery updates.",
        "data_categories": ["contact", "shipping", "transactional"],
        "default_ttl_days": 365,
        "legal_basis": "CONTRACT",
        "downstream_systems": ["orders", "logistics_webhook"],
    },
    ConsentPurpose.SUPPORT_RESPONSE: {
        "label": "Customer Support",
        "description": "Investigating and responding to open customer tickets.",
        "data_categories": ["contact", "support_text"],
        "default_ttl_days": 365,
        "legal_basis": "CONSENT",
        "downstream_systems": ["tickets", "support_portal"],
    },
    ConsentPurpose.ANALYTICS: {
        "label": "Product Analytics",
        "description": "Aggregated location and behavioral usage analytics.",
        "data_categories": ["location", "telemetry"],
        "default_ttl_days": 90,
        "legal_basis": "CONSENT",
        "downstream_systems": ["data/analytics/events"],
    },
}


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class SQLiteConsentRepository:
    """Zero-extra-dependency SQLite consent repository matching ConsentRepository protocol."""

    def __init__(self, db_path: Path | None = None, audit_service=None):
        self.db_path = db_path or DB_PATH
        self.audit_service = audit_service
        self.create_tables()

    def _connect(self) -> sqlite3.Connection:
        safe_path = resolve_data_path(self.db_path)
        conn = sqlite3.connect(safe_path, timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def create_tables(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS consent_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    covered_fields TEXT NOT NULL,
                    status TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    granted_at TEXT,
                    withdrawn_at TEXT,
                    expires_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    source TEXT NOT NULL,
                    UNIQUE(user_id, purpose)
                );

                CREATE TABLE IF NOT EXISTS consent_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    user_id TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    action TEXT NOT NULL,
                    fields TEXT NOT NULL,
                    previous_status TEXT NOT NULL,
                    new_status TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    source TEXT NOT NULL,
                    previous_hash TEXT,
                    event_hash TEXT UNIQUE NOT NULL
                );

                CREATE TABLE IF NOT EXISTS consent_propagations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    target_system TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    propagated_at TEXT NOT NULL
                );
                """
            )
            # Ensure newer columns exist if DB was created by legacy SQLAlchemy repo.
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(consent_records)").fetchall()}
            if "version" not in cols:
                conn.execute("ALTER TABLE consent_records ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
            if "expires_at" not in cols:
                conn.execute("ALTER TABLE consent_records ADD COLUMN expires_at TEXT")
            conn.commit()
        finally:
            conn.close()

    def user_exists(self, user_id: str) -> bool:
        conn = self._connect()
        try:
            row = conn.execute("SELECT 1 FROM users WHERE id = ? LIMIT 1", (user_id,)).fetchone()
            return row is not None
        finally:
            conn.close()

    def list_users(self, search: str = "", limit: int = 25) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if search.strip():
                like = f"%{search.strip()}%"
                rows = conn.execute(
                    "SELECT id, name, city, created_at FROM users WHERE id LIKE ? OR name LIKE ? ORDER BY id LIMIT ?",
                    (like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, name, city, created_at FROM users ORDER BY id LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def get_current(self, user_id: str, purpose: ConsentPurpose) -> ConsentRecord | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM consent_records WHERE user_id = ? AND purpose = ?",
                (user_id, purpose.value),
            ).fetchone()
            if row is None:
                return None
            fields = json.loads(row["covered_fields"]) if isinstance(row["covered_fields"], str) else row["covered_fields"]
            return ConsentRecord(
                user_id=row["user_id"],
                purpose=ConsentPurpose(row["purpose"]),
                fields=tuple(fields),
                status=ConsentStatus(row["status"]),
                updated_at=_parse_dt(row["updated_at"]),
                actor=row["actor"],
                source=row["source"],
            )
        finally:
            conn.close()

    def get_enriched_record(self, user_id: str, purpose: ConsentPurpose) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM consent_records WHERE user_id = ? AND purpose = ?",
                (user_id, purpose.value),
            ).fetchone()
            if row is None:
                return None
            d = dict(row)
            d["covered_fields"] = json.loads(d["covered_fields"]) if isinstance(d["covered_fields"], str) else d["covered_fields"]
            expires_at = d.get("expires_at")
            is_expired = False
            if expires_at and d["status"] == "GRANTED":
                is_expired = _parse_dt(expires_at) <= datetime.now(timezone.utc)
            d["is_expired"] = is_expired
            return d
        finally:
            conn.close()

    @staticmethod
    def _calculate_hash(payload: dict[str, Any]) -> str:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def save_transition(self, record: ConsentRecord, event: ConsentAuditEvent) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            prev = conn.execute(
                "SELECT event_hash FROM consent_audit ORDER BY id DESC LIMIT 1"
            ).fetchone()
            previous_hash = prev["event_hash"] if prev else None
            payload = {
                "event_id": event.event_id,
                "user_id": event.user_id,
                "purpose": event.purpose.value,
                "action": event.action,
                "fields": sorted(event.fields),
                "previous_status": event.previous_status.value,
                "new_status": event.new_status.value,
                "occurred_at": event.occurred_at.isoformat(),
                "actor": event.actor,
                "source": event.source,
                "previous_hash": previous_hash,
            }
            event_hash = self._calculate_hash(payload)

            now_iso = record.updated_at.isoformat()
            ttl_days = PURPOSE_DESCRIPTIONS.get(record.purpose, {}).get("default_ttl_days", 180)
            expires_at = (
                (record.updated_at + timedelta(days=ttl_days)).isoformat()
                if record.status == ConsentStatus.GRANTED
                else None
            )

            existing = conn.execute(
                "SELECT version FROM consent_records WHERE user_id = ? AND purpose = ?",
                (record.user_id, record.purpose.value),
            ).fetchone()

            fields_json = json.dumps(sorted(record.fields))
            if existing is None:
                version = 1
                conn.execute(
                    """
                    INSERT INTO consent_records (
                        user_id, purpose, covered_fields, status, version,
                        granted_at, withdrawn_at, expires_at, created_at, updated_at, actor, source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.user_id,
                        record.purpose.value,
                        fields_json,
                        record.status.value,
                        version,
                        now_iso if record.status == ConsentStatus.GRANTED else None,
                        now_iso if record.status == ConsentStatus.WITHDRAWN else None,
                        expires_at,
                        now_iso,
                        now_iso,
                        record.actor,
                        record.source,
                    ),
                )
            else:
                version = int(existing["version"] or 1) + 1
                conn.execute(
                    """
                    UPDATE consent_records
                    SET covered_fields = ?, status = ?, version = ?,
                        granted_at = CASE WHEN ? = 'GRANTED' THEN ? ELSE granted_at END,
                        withdrawn_at = CASE WHEN ? = 'WITHDRAWN' THEN ? ELSE NULL END,
                        expires_at = ?,
                        updated_at = ?, actor = ?, source = ?
                    WHERE user_id = ? AND purpose = ?
                    """,
                    (
                        fields_json,
                        record.status.value,
                        version,
                        record.status.value,
                        now_iso,
                        record.status.value,
                        now_iso,
                        expires_at,
                        now_iso,
                        record.actor,
                        record.source,
                        record.user_id,
                        record.purpose.value,
                    ),
                )

            conn.execute(
                """
                INSERT INTO consent_audit (
                    event_id, user_id, purpose, action, fields,
                    previous_status, new_status, occurred_at, actor, source,
                    previous_hash, event_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.user_id,
                    event.purpose.value,
                    event.action,
                    json.dumps(sorted(event.fields)),
                    event.previous_status.value,
                    event.new_status.value,
                    event.occurred_at.isoformat(),
                    event.actor,
                    event.source,
                    previous_hash,
                    event_hash,
                ),
            )

            # Withdrawal propagation records
            targets = PURPOSE_DESCRIPTIONS.get(record.purpose, {}).get("downstream_systems", [])
            prop_action = "SUPPRESS_PROCESSING" if record.status == ConsentStatus.WITHDRAWN else "ENABLE_PROCESSING"
            for target in targets:
                conn.execute(
                    """
                    INSERT INTO consent_propagations (
                        event_id, user_id, purpose, target_system, action, status, propagated_at
                    ) VALUES (?, ?, ?, ?, ?, 'ACKNOWLEDGED', ?)
                    """,
                    (event.event_id, record.user_id, record.purpose.value, target, prop_action, now_iso),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        # Mirror to unified HMAC-SHA256 audit chain
        if self.audit_service is not None:
            self.audit_service.record_event(
                event_type=f"CONSENT_{event.action}",
                actor_id=event.actor,
                subject_id=event.user_id,
                purpose=event.purpose.value,
                resource=f"consent:{event.user_id}/{event.purpose.value}",
                action=event.action,
                outcome="SUCCESS",
                metadata={
                    "fields": sorted(event.fields),
                    "previous_status": event.previous_status.value,
                    "new_status": event.new_status.value,
                    "version": version,
                    "source": event.source,
                    "propagated_to": PURPOSE_DESCRIPTIONS.get(record.purpose, {}).get("downstream_systems", []),
                },
            )

    def get_audit_history(self, user_id: str) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM consent_audit WHERE user_id = ? ORDER BY id DESC",
                (user_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["fields"] = json.loads(d["fields"]) if isinstance(d["fields"], str) else d["fields"]
                out.append(d)
            return out
        finally:
            conn.close()

    def get_propagations(self, user_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            if user_id:
                rows = conn.execute(
                    "SELECT * FROM consent_propagations WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                    (user_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM consent_propagations ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def set_expiry(self, user_id: str, purpose: ConsentPurpose, expires_at: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            conn.execute(
                "UPDATE consent_records SET expires_at = ? WHERE user_id = ? AND purpose = ?",
                (expires_at, user_id, purpose.value),
            )
            conn.commit()
        finally:
            conn.close()
        return self.get_enriched_record(user_id, purpose)

    def get_summary_metrics(self) -> dict[str, Any]:
        conn = self._connect()
        try:
            total_users = int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
            rows = conn.execute("SELECT status, purpose, COUNT(*) as cnt FROM consent_records GROUP BY status, purpose").fetchall()
            granted = sum(int(r["cnt"]) for r in rows if r["status"] == "GRANTED")
            withdrawn = sum(int(r["cnt"]) for r in rows if r["status"] == "WITHDRAWN")
            audit_count = int(conn.execute("SELECT COUNT(*) FROM consent_audit").fetchone()[0])
            by_purpose: dict[str, dict[str, int]] = {}
            for p in ConsentPurpose:
                by_purpose[p.value] = {"GRANTED": 0, "WITHDRAWN": 0}
            for r in rows:
                if r["purpose"] in by_purpose and r["status"] in by_purpose[r["purpose"]]:
                    by_purpose[r["purpose"]][r["status"]] = int(r["cnt"])
            return {
                "total_users": total_users,
                "granted_records": granted,
                "withdrawn_records": withdrawn,
                "consent_audit_events": audit_count,
                "by_purpose": by_purpose,
            }
        finally:
            conn.close()

    def verify_audit_chain(self) -> bool:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM consent_audit ORDER BY id ASC").fetchall()
        finally:
            conn.close()
        expected_prev = None
        for row in rows:
            if row["previous_hash"] != expected_prev:
                return False
            fields = json.loads(row["fields"]) if isinstance(row["fields"], str) else row["fields"]
            payload = {
                "event_id": row["event_id"],
                "user_id": row["user_id"],
                "purpose": row["purpose"],
                "action": row["action"],
                "fields": sorted(fields),
                "previous_status": row["previous_status"],
                "new_status": row["new_status"],
                "occurred_at": row["occurred_at"],
                "actor": row["actor"],
                "source": row["source"],
                "previous_hash": row["previous_hash"],
            }
            if self._calculate_hash(payload) != row["event_hash"]:
                return False
            expected_prev = row["event_hash"]
        return True
