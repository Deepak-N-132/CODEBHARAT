"""Advanced Cybersecurity Intelligence: Isolation Forest, explainable risk scoring, event correlation, export manifests, and controlled response."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from backend.config import DB_PATH, GOVERNANCE_DB_PATH, LOG_PATH, resolve_data_path
from backend.breach_detection.exposure_mapper import EXPOSURE_FIELDS
from backend.breach_detection.log_parser import scan_access_logs


# Configurable prototype risk weights (PDF §7: explicitly prototype choices, not standards).
RISK_WEIGHTS: dict[str, float] = {
    "volume_score": 0.28,
    "sensitivity_score": 0.22,
    "anomaly_score": 0.20,
    "off_hours_score": 0.12,
    "correlation_score": 0.10,
    "export_action_score": 0.08,
}

TABLE_SENSITIVITY: dict[str, float] = {
    "users": 1.0,
    "tickets": 0.8,
    "orders": 0.7,
    "marketing_list": 0.65,
    "unknown": 0.4,
}

VALID_INCIDENT_STATUSES = {"OPEN", "INVESTIGATING", "CONTAINED", "RESOLVED", "FALSE_POSITIVE"}


# ---------------------------------------------------------
# Pure-NumPy Isolation Forest (Liu et al. 2008)
# ---------------------------------------------------------

class _IsolationNode:
    __slots__ = ("feature", "split", "left", "right", "size")

    def __init__(self, size: int, feature: int = -1, split: float = 0.0, left=None, right=None):
        self.size = size
        self.feature = feature
        self.split = split
        self.left = left
        self.right = right


def _avg_path_length(n: int) -> float:
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    euler = 0.5772156649
    return 2.0 * (math.log(n - 1) + euler) - (2.0 * (n - 1) / n)


class SimpleIsolationForest:
    """Lightweight Isolation Forest implemented on NumPy for zero-extra-wheel reliability."""

    def __init__(self, n_trees: int = 64, sample_size: int = 128, random_state: int = 42):
        self.n_trees = n_trees
        self.sample_size = sample_size
        self.rng = np.random.default_rng(random_state)
        self.trees: list[_IsolationNode] = []
        self._c_n: float = 1.0

    def _build(self, X: np.ndarray, depth: int, max_depth: int) -> _IsolationNode:
        n, d = X.shape
        if depth >= max_depth or n <= 1:
            return _IsolationNode(size=n)
        feat = int(self.rng.integers(0, d))
        col = X[:, feat]
        lo, hi = float(np.min(col)), float(np.max(col))
        if hi <= lo:
            return _IsolationNode(size=n)
        split = float(self.rng.uniform(lo, hi))
        left_mask = col < split
        if not np.any(left_mask) or np.all(left_mask):
            return _IsolationNode(size=n)
        return _IsolationNode(
            size=n,
            feature=feat,
            split=split,
            left=self._build(X[left_mask], depth + 1, max_depth),
            right=self._build(X[~left_mask], depth + 1, max_depth),
        )

    def _path_length(self, x: np.ndarray, node: _IsolationNode, depth: int) -> float:
        if node.left is None or node.right is None or node.feature == -1:
            return depth + _avg_path_length(node.size)
        if x[node.feature] < node.split:
            return self._path_length(x, node.left, depth + 1)
        return self._path_length(x, node.right, depth + 1)

    def fit(self, X: np.ndarray) -> "SimpleIsolationForest":
        n = X.shape[0]
        if n == 0:
            return self
        sub = min(self.sample_size, n)
        max_depth = max(1, int(math.ceil(math.log2(max(2, sub)))))
        self._c_n = max(1e-6, _avg_path_length(sub))
        self.trees = []
        for _ in range(self.n_trees):
            idx = self.rng.choice(n, size=sub, replace=False) if n > sub else np.arange(n)
            self.trees.append(self._build(X[idx], 0, max_depth))
        return self

    def score_samples(self, X: np.ndarray) -> np.ndarray:
        """Return normalized anomaly scores in [0, 1] (higher = more anomalous)."""
        if not self.trees or X.shape[0] == 0:
            return np.zeros(X.shape[0], dtype=float)
        scores = np.empty(X.shape[0], dtype=float)
        for i, row in enumerate(X):
            avg_h = float(np.mean([self._path_length(row, t, 0) for t in self.trees]))
            scores[i] = float(2.0 ** (-avg_h / self._c_n))
        return np.clip(scores, 0.0, 1.0)


# ---------------------------------------------------------
# Cyber Intelligence Service
# ---------------------------------------------------------

def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _extract_table(endpoint: str) -> str:
    if "table=" in endpoint:
        return endpoint.split("table=", 1)[1].split("&", 1)[0]
    if "/api/users/" in endpoint:
        return "users"
    if "/api/orders/" in endpoint:
        return "orders"
    if "/api/tickets/" in endpoint:
        return "tickets"
    return "unknown"


class CyberIntelligenceService:
    """Ingests security events, detects anomalies, correlates signals, tracks manifests, and manages incidents."""

    def __init__(self, audit_service=None):
        self.audit_service = audit_service
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        safe = resolve_data_path(GOVERNANCE_DB_PATH)
        safe.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(safe, timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS security_events (
                    event_id TEXT PRIMARY KEY,
                    occurred_at TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    session_id TEXT,
                    method TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    resource_table TEXT NOT NULL,
                    rows_accessed INTEGER NOT NULL,
                    is_export INTEGER NOT NULL DEFAULT 0,
                    anomaly_score REAL NOT NULL DEFAULT 0.0,
                    risk_score REAL NOT NULL DEFAULT 0.0,
                    risk_level TEXT NOT NULL DEFAULT 'LOW',
                    source TEXT NOT NULL DEFAULT 'access_log',
                    manifest_id TEXT,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS export_manifests (
                    manifest_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    table_name TEXT NOT NULL,
                    record_count INTEGER NOT NULL,
                    exported_user_ids_json TEXT NOT NULL,
                    exposed_fields_json TEXT NOT NULL,
                    evidence_type TEXT NOT NULL,
                    note TEXT
                );

                CREATE TABLE IF NOT EXISTS breach_incidents (
                    incident_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    activity TEXT NOT NULL,
                    table_name TEXT NOT NULL,
                    risk_score REAL NOT NULL,
                    risk_level TEXT NOT NULL,
                    anomaly_score REAL NOT NULL,
                    records_accessed INTEGER NOT NULL,
                    affected_count INTEGER NOT NULL,
                    affected_user_ids_json TEXT NOT NULL,
                    exposed_fields_json TEXT NOT NULL,
                    exposure_scope TEXT NOT NULL,
                    scope_note TEXT NOT NULL,
                    manifest_id TEXT,
                    risk_breakdown_json TEXT NOT NULL,
                    correlated_event_ids_json TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    status_history_json TEXT NOT NULL DEFAULT '[]',
                    response_actions_json TEXT NOT NULL DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS contained_actors (
                    actor_id TEXT PRIMARY KEY,
                    contained_at TEXT NOT NULL,
                    contained_by TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1
                );
                """
            )
            conn.commit()
        finally:
            conn.close()

    def _featurize(self, events: list[dict[str, Any]]) -> np.ndarray:
        """Build numeric feature matrix: [log1p(rows), is_export, hour, is_off_hours, table_sensitivity, actor_event_count]."""
        actor_counts: dict[str, int] = {}
        for ev in events:
            actor_counts[ev["actor_id"]] = actor_counts.get(ev["actor_id"], 0) + 1

        feats = []
        for ev in events:
            ts_str = ev["occurred_at"]
            try:
                dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
            except ValueError:
                dt = _utc_now()
            hour = dt.hour
            is_off_hours = 1.0 if (hour < 8 or hour >= 20) else 0.0
            rows = max(0, int(ev["rows_accessed"]))
            is_export = 1.0 if ev.get("is_export") else 0.0
            sens = TABLE_SENSITIVITY.get(ev.get("resource_table", "unknown"), 0.4)
            feats.append([
                math.log1p(rows),
                is_export,
                float(hour),
                is_off_hours,
                sens,
                float(actor_counts.get(ev["actor_id"], 1)),
            ])
        return np.array(feats, dtype=float) if feats else np.empty((0, 6), dtype=float)

    def _compute_explainable_risk(
        self,
        *,
        rows: int,
        table: str,
        is_export: bool,
        occurred_at: str,
        ml_score: float,
        correlated_count: int,
    ) -> tuple[float, str, dict[str, Any]]:
        try:
            dt = datetime.fromisoformat(str(occurred_at).replace("Z", "+00:00"))
        except ValueError:
            dt = _utc_now()
        hour = dt.hour
        off_hours = 1.0 if (hour < 8 or hour >= 20) else 0.0
        volume_norm = min(1.0, math.log1p(max(0, rows)) / math.log1p(500))
        sensitivity = TABLE_SENSITIVITY.get(table, 0.4)
        corr_norm = min(1.0, max(0, correlated_count - 1) / 4.0)
        export_norm = 1.0 if is_export else 0.1

        factors = {
            "volume_score": round(volume_norm, 3),
            "sensitivity_score": round(sensitivity, 3),
            "anomaly_score": round(float(ml_score), 3),
            "off_hours_score": round(off_hours, 3),
            "correlation_score": round(corr_norm, 3),
            "export_action_score": round(export_norm, 3),
        }
        weighted = sum(factors[k] * RISK_WEIGHTS[k] for k in RISK_WEIGHTS)
        score_100 = round(min(100.0, weighted * 100.0), 1)

        if score_100 >= 70.0 or (is_export and rows >= 400):
            level = "HIGH"
        elif score_100 >= 45.0 or (is_export and rows >= 100):
            level = "MEDIUM"
        else:
            level = "LOW"

        breakdown = {
            "score": score_100,
            "level": level,
            "factors": factors,
            "weights": RISK_WEIGHTS,
            "explanation": (
                f"Weighted risk {score_100}/100 ({level}): "
                f"volume={rows} rows, table={table} (sens {sensitivity}), "
                f"Isolation Forest={round(ml_score, 2)}, off_hours={'yes' if off_hours else 'no'}, "
                f"correlated_events={correlated_count}."
            ),
        }
        return score_100, level, breakdown

    def sync_access_logs(self) -> dict[str, Any]:
        """Parse access.log into security_events and run ML + correlation analysis."""
        log_file = LOG_PATH / "access.log"
        if not log_file.is_file():
            return {"synced_events": 0, "malformed_lines": 0, "incidents_created": 0}

        scan = scan_access_logs(log_file)
        conn = self._connect()
        inserted = 0
        try:
            for rec in scan.records:
                endpoint = rec["endpoint"]
                table = _extract_table(endpoint)
                is_export = 1 if "/api/admin/export" in endpoint else 0
                ev_id = rec["event_id"]
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO security_events (
                        event_id, occurred_at, actor_id, session_id, method, endpoint,
                        resource_table, rows_accessed, is_export, source, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'access_log', ?)
                    """,
                    (
                        ev_id,
                        rec["timestamp"].isoformat(),
                        rec["staff_id"],
                        f"log_{rec['staff_id']}",
                        rec["method"],
                        endpoint,
                        table,
                        int(rec["rows"]),
                        is_export,
                        json.dumps({"line_number": rec["line_number"]}),
                    ),
                )
                inserted += cur.rowcount
            conn.commit()
        finally:
            conn.close()

        analysis = self.reanalyze_events()
        return {
            "synced_events": inserted,
            "total_log_lines": len(scan.records),
            "malformed_lines": scan.malformed_lines,
            **analysis,
        }

    def ingest_event(
        self,
        *,
        actor_id: str,
        method: str,
        endpoint: str,
        rows_accessed: int,
        session_id: str | None = None,
        occurred_at: str | None = None,
        manifest_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        source: str = "api_ingest",
    ) -> dict[str, Any]:
        event_id = str(uuid.uuid4())
        ts = occurred_at or _utc_now().isoformat()
        table = _extract_table(endpoint)
        is_export = 1 if ("export" in endpoint.lower() or rows_accessed >= 50) else 0

        conn = self._connect()
        try:
            conn.execute(
                """
                INSERT INTO security_events (
                    event_id, occurred_at, actor_id, session_id, method, endpoint,
                    resource_table, rows_accessed, is_export, source, manifest_id, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id, ts, actor_id, session_id or f"sess_{actor_id}",
                    method.upper(), endpoint, table, int(rows_accessed),
                    is_export, source, manifest_id, json.dumps(metadata or {}),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        analysis = self.reanalyze_events()
        if self.audit_service is not None:
            self.audit_service.record_event(
                event_type="SECURITY_EVENT_INGESTED",
                actor_id=actor_id,
                resource=endpoint,
                action=method.upper(),
                outcome="RECORDED",
                session_id=session_id,
                metadata={"rows_accessed": rows_accessed, "table": table, "manifest_id": manifest_id},
            )
        return {"event_id": event_id, "table": table, "is_export": bool(is_export), **analysis}

    def simulate_bulk_export_attack(self, *, actor_id: str = "staff_9", table: str = "users", row_limit: int = 500) -> dict[str, Any]:
        """Controlled Judges' Demo: generates correlated suspicious reads + a bulk export with a REAL export manifest."""
        if table not in {"users", "orders", "tickets"}:
            raise ValueError("Table must be users, orders, or tickets.")

        db_path = resolve_data_path(DB_PATH)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(f"SELECT * FROM {table} LIMIT ?", (max(1, min(row_limit, 500)),)).fetchall()
            cols = [d[0] for d in conn.execute(f"SELECT * FROM {table} LIMIT 1").description or []]
            exposed_fields = [f for f in EXPOSURE_FIELDS.get(table, []) if f in cols]
            user_ids = sorted({
                str(r["id"] if table == "users" else r["user_id"])
                for r in rows
                if (r["id"] if table == "users" else r["user_id"]) is not None
            })
        finally:
            conn.close()

        now = _utc_now()
        # Create reliable export manifest (NOT an approximation!)
        manifest_id = f"MAN-{uuid.uuid4().hex[:10].upper()}"
        gconn = self._connect()
        try:
            gconn.execute(
                """
                INSERT INTO export_manifests (
                    manifest_id, created_at, actor_id, table_name, record_count,
                    exported_user_ids_json, exposed_fields_json, evidence_type, note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'EXACT_MANIFEST', ?)
                """,
                (
                    manifest_id,
                    now.isoformat(),
                    actor_id,
                    table,
                    len(rows),
                    json.dumps(user_ids),
                    json.dumps(exposed_fields),
                    "Verified export manifest captured at the privacy-aware API gateway during controlled simulation.",
                ),
            )
            gconn.commit()
        finally:
            gconn.close()

        session_id = f"sim_{uuid.uuid4().hex[:6]}"
        # 2 reconnaissance accesses followed by bulk export in same time window
        for offset_sec, uid in ((40, "user_402"), (20, "user_101")):
            self.ingest_event(
                actor_id=actor_id,
                method="GET",
                endpoint=f"/api/users/{uid}",
                rows_accessed=1,
                session_id=session_id,
                occurred_at=(now - timedelta(seconds=offset_sec)).isoformat(),
                source="demo_simulation",
                metadata={"simulation": True, "stage": "reconnaissance"},
            )

        res = self.ingest_event(
            actor_id=actor_id,
            method="GET",
            endpoint=f"/api/admin/export?table={table}",
            rows_accessed=len(rows),
            session_id=session_id,
            occurred_at=now.isoformat(),
            manifest_id=manifest_id,
            source="demo_simulation",
            metadata={"simulation": True, "stage": "bulk_export"},
        )

        # Also append to disposable test_seed_app/logs/access.log for completeness
        try:
            log_file = resolve_data_path(LOG_PATH / "access.log")
            log_file.parent.mkdir(parents=True, exist_ok=True)
            with log_file.open("a", encoding="utf-8") as f:
                f.write(f"{now.strftime('%Y-%m-%d %H:%M:%S')} admin={actor_id} GET /api/admin/export?table={table} rows={len(rows)}\n")
        except (OSError, ValueError):
            pass

        if self.audit_service is not None:
            self.audit_service.record_event(
                event_type="DEMO_BULK_EXPORT_SIMULATED",
                actor_id=actor_id,
                resource=f"database:{table}",
                action="SIMULATE_BULK_EXPORT",
                outcome="INCIDENT_TRIGGERED",
                session_id=session_id,
                metadata={"manifest_id": manifest_id, "rows": len(rows), "affected_users": len(user_ids)},
            )
        return {
            "manifest_id": manifest_id,
            "session_id": session_id,
            "actor_id": actor_id,
            "table": table,
            "records_exported": len(rows),
            "affected_users": len(user_ids),
            "evidence_type": "EXACT_MANIFEST",
            **res,
        }

    def reanalyze_events(self) -> dict[str, Any]:
        """Run Isolation Forest + actor/session time-window correlation + explainable risk scoring."""
        conn = self._connect()
        try:
            rows = [dict(r) for r in conn.execute("SELECT * FROM security_events ORDER BY occurred_at ASC").fetchall()]
            if not rows:
                return {"events_analyzed": 0, "incidents_created": 0, "high_risk_count": 0}

            X = self._featurize(rows)
            model = SimpleIsolationForest(n_trees=48, sample_size=min(128, max(8, len(rows))), random_state=42)
            model.fit(X)
            ml_scores = model.score_samples(X)

            # Time-window (15 min) actor/session correlation
            window = timedelta(minutes=15)
            parsed_times: list[datetime] = []
            for r in rows:
                try:
                    dt = datetime.fromisoformat(str(r["occurred_at"]).replace("Z", "+00:00"))
                    parsed_times.append(dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))
                except ValueError:
                    parsed_times.append(_utc_now())

            correlated_groups: dict[str, list[str]] = {}
            for i, r in enumerate(rows):
                group = [r["event_id"]]
                for j, other in enumerate(rows):
                    if i == j:
                        continue
                    if other["actor_id"] == r["actor_id"] and abs((parsed_times[i] - parsed_times[j]).total_seconds()) <= window.total_seconds():
                        group.append(other["event_id"])
                correlated_groups[r["event_id"]] = group

            incidents_created = 0
            high_risk_count = 0

            for idx, r in enumerate(rows):
                ml_score = float(ml_scores[idx])
                corr_ids = correlated_groups[r["event_id"]]
                score_100, level, breakdown = self._compute_explainable_risk(
                    rows=int(r["rows_accessed"]),
                    table=r["resource_table"],
                    is_export=bool(r["is_export"]),
                    occurred_at=r["occurred_at"],
                    ml_score=ml_score,
                    correlated_count=len(corr_ids),
                )
                conn.execute(
                    "UPDATE security_events SET anomaly_score = ?, risk_score = ?, risk_level = ? WHERE event_id = ?",
                    (round(ml_score, 4), score_100, level, r["event_id"]),
                )
                if level == "HIGH":
                    high_risk_count += 1

                # Create incident for HIGH or MEDIUM bulk export / strong anomaly
                should_incident = level == "HIGH" or (bool(r["is_export"]) and int(r["rows_accessed"]) >= 100)
                if should_incident:
                    incident_id = hashlib.sha256(f"{r['event_id']}|{r['resource_table']}".encode("utf-8")).hexdigest()[:16].upper()
                    incident_id = f"INC-{incident_id}"
                    exists = conn.execute(
                        "SELECT 1 FROM breach_incidents WHERE incident_id = ?", (incident_id,)
                    ).fetchone()
                    if not exists:
                        exposure = self._resolve_exposure(conn, r["resource_table"], r.get("manifest_id"))
                        now_iso = _utc_now().isoformat()
                        activity = (
                            "Large bulk data export" if int(r["rows_accessed"]) >= 400
                            else "Suspicious bulk data export" if r["is_export"]
                            else "Anomalous data access burst"
                        )
                        reason = f"{r['rows_accessed']} record(s) accessed on {r['resource_table']} by {r['actor_id']} (risk {score_100}/100)"
                        conn.execute(
                            """
                            INSERT INTO breach_incidents (
                                incident_id, created_at, updated_at, actor_id, activity, table_name,
                                risk_score, risk_level, anomaly_score, records_accessed,
                                affected_count, affected_user_ids_json, exposed_fields_json,
                                exposure_scope, scope_note, manifest_id, risk_breakdown_json,
                                correlated_event_ids_json, reason, status, status_history_json, response_actions_json
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', '[]', '[]')
                            """,
                            (
                                incident_id, now_iso, now_iso, r["actor_id"], activity, r["resource_table"],
                                score_100, level, round(ml_score, 4), int(r["rows_accessed"]),
                                exposure["affected_count"],
                                json.dumps(exposure["affected_user_ids"][:100]),
                                json.dumps(exposure["exposed_fields"]),
                                exposure["exposure_scope"],
                                exposure["scope_note"],
                                r.get("manifest_id"),
                                json.dumps(breakdown),
                                json.dumps(corr_ids[:20]),
                                reason,
                            ),
                        )
                        incidents_created += 1

            conn.commit()
            return {
                "events_analyzed": len(rows),
                "incidents_created": incidents_created,
                "high_risk_count": high_risk_count,
            }
        finally:
            conn.close()

    def _resolve_exposure(self, gconn: sqlite3.Connection, table_name: str, manifest_id: str | None) -> dict[str, Any]:
        if manifest_id:
            m = gconn.execute("SELECT * FROM export_manifests WHERE manifest_id = ?", (manifest_id,)).fetchone()
            if m:
                user_ids = json.loads(m["exported_user_ids_json"])
                fields = json.loads(m["exposed_fields_json"])
                return {
                    "affected_count": len(user_ids),
                    "affected_user_ids": user_ids,
                    "exposed_fields": fields,
                    "exposure_scope": "VERIFIED_EXPORT_MANIFEST",
                    "scope_note": f"Backed by exact gateway export manifest {manifest_id} ({m['record_count']} rows).",
                }

        # Fallback: table-level approximation (explicitly labeled as approximation per PDF §15)
        try:
            db_path = resolve_data_path(DB_PATH)
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            try:
                allowed = {"users", "orders", "tickets", "marketing_list"}
                tbl = table_name if table_name in allowed else "users"
                rows = conn.execute(f"SELECT * FROM {tbl}").fetchall()
                cols = [d[0] for d in conn.execute(f"SELECT * FROM {tbl} LIMIT 1").description or []]
                fields = [f for f in EXPOSURE_FIELDS.get(tbl, cols) if f in cols]
                if tbl == "users":
                    ids = sorted({str(r["id"]) for r in rows})
                elif tbl == "marketing_list":
                    ids = [f"mkt_row_{i}" for i in range(len(rows))]
                else:
                    ids = sorted({str(r["user_id"]) for r in rows if r["user_id"] is not None})
                return {
                    "affected_count": len(ids),
                    "affected_user_ids": ids,
                    "exposed_fields": fields,
                    "exposure_scope": "TABLE_LEVEL_APPROXIMATION",
                    "scope_note": "No export manifest was attached to this legacy log line. Count reflects current table size as an approximation only.",
                }
            finally:
                conn.close()
        except Exception:
            return {
                "affected_count": 0,
                "affected_user_ids": [],
                "exposed_fields": EXPOSURE_FIELDS.get(table_name, []),
                "exposure_scope": "UNAVAILABLE",
                "scope_note": "Unable to inspect source table.",
            }

    def list_incidents(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM breach_incidents ORDER BY risk_score DESC, created_at DESC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["affected_user_ids"] = json.loads(d.pop("affected_user_ids_json", "[]"))
                d["exposed_fields"] = json.loads(d.pop("exposed_fields_json", "[]"))
                d["risk_breakdown"] = json.loads(d.pop("risk_breakdown_json", "{}"))
                d["correlated_event_ids"] = json.loads(d.pop("correlated_event_ids_json", "[]"))
                d["status_history"] = json.loads(d.pop("status_history_json", "[]"))
                d["response_actions"] = json.loads(d.pop("response_actions_json", "[]"))
                out.append(d)
            return out
        finally:
            conn.close()

    def get_incident(self, incident_id: str) -> dict[str, Any] | None:
        return next((i for i in self.list_incidents() if i["incident_id"] == incident_id), None)

    def update_incident_status(
        self,
        incident_id: str,
        *,
        new_status: str,
        actor_id: str,
        note: str = "",
        contain_actor: bool = False,
    ) -> dict[str, Any] | None:
        status_up = new_status.strip().upper()
        if status_up not in VALID_INCIDENT_STATUSES:
            raise ValueError(f"Invalid status '{status_up}'. Allowed: {sorted(VALID_INCIDENT_STATUSES)}")

        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM breach_incidents WHERE incident_id = ?", (incident_id,)).fetchone()
            if not row:
                return None
            now_iso = _utc_now().isoformat()
            history = json.loads(row["status_history_json"] or "[]")
            actions = json.loads(row["response_actions_json"] or "[]")
            history.append({
                "old_status": row["status"],
                "new_status": status_up,
                "changed_by": actor_id,
                "changed_at": now_iso,
                "note": note,
            })
            if contain_actor or status_up == "CONTAINED":
                conn.execute(
                    """
                    INSERT INTO contained_actors (actor_id, contained_at, contained_by, reason, active)
                    VALUES (?, ?, ?, ?, 1)
                    ON CONFLICT(actor_id) DO UPDATE SET
                        contained_at = excluded.contained_at,
                        contained_by = excluded.contained_by,
                        reason = excluded.reason,
                        active = 1
                    """,
                    (row["actor_id"], now_iso, actor_id, note or f"Contained via incident {incident_id}"),
                )
                actions.append({
                    "action": "CONTAIN_ACTOR",
                    "target_actor": row["actor_id"],
                    "performed_by": actor_id,
                    "performed_at": now_iso,
                    "note": note or "Actor access suspended pending review.",
                })
            elif status_up in {"RESOLVED", "FALSE_POSITIVE"}:
                actions.append({
                    "action": f"MARK_{status_up}",
                    "performed_by": actor_id,
                    "performed_at": now_iso,
                    "note": note or "Incident closed by responder.",
                })

            conn.execute(
                """
                UPDATE breach_incidents
                SET status = ?, updated_at = ?, status_history_json = ?, response_actions_json = ?
                WHERE incident_id = ?
                """,
                (status_up, now_iso, json.dumps(history), json.dumps(actions), incident_id),
            )
            conn.commit()
        finally:
            conn.close()

        if self.audit_service is not None:
            self.audit_service.record_event(
                event_type="INCIDENT_STATUS_UPDATED",
                actor_id=actor_id,
                resource=f"incident:{incident_id}",
                action="UPDATE_STATUS",
                outcome=status_up,
                metadata={"note": note, "contain_actor": contain_actor},
            )
        return self.get_incident(incident_id)

    def list_events(self, limit: int = 80) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM security_events ORDER BY occurred_at DESC LIMIT ?",
                (max(1, min(limit, 500)),),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["metadata"] = json.loads(d.pop("metadata_json", "{}"))
                d["is_export"] = bool(d["is_export"])
                out.append(d)
            return out
        finally:
            conn.close()

    def list_contained_actors(self) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            return [dict(r) for r in conn.execute("SELECT * FROM contained_actors WHERE active = 1 ORDER BY contained_at DESC").fetchall()]
        finally:
            conn.close()

    def release_actor(self, actor_id: str, *, released_by: str, note: str = "") -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM contained_actors WHERE actor_id = ? AND active = 1", (actor_id,)).fetchone()
            if not row:
                return None
            conn.execute("UPDATE contained_actors SET active = 0 WHERE actor_id = ?", (actor_id,))
            conn.commit()
        finally:
            conn.close()
        if self.audit_service is not None:
            self.audit_service.record_event(
                event_type="ACTOR_RELEASED",
                actor_id=released_by,
                resource=f"actor:{actor_id}",
                action="RELEASE_CONTAINMENT",
                outcome="SUCCESS",
                metadata={"note": note or "Manual review completed; actor restored."},
            )
        return {"actor_id": actor_id, "released_by": released_by, "active": False, "released_at": _utc_now().isoformat()}

    def evaluate_ml_model(self) -> dict[str, Any]:
        """Evaluate Isolation Forest on a deterministic labelled synthetic dataset (PDF §10)."""
        rng = np.random.default_rng(2026)
        n_normal = 180
        n_anom = 20

        # Features: [log1p(rows), is_export, hour, is_off_hours, table_sensitivity, actor_event_count]
        normal_rows = rng.integers(1, 5, size=n_normal)
        normal_hours = rng.integers(9, 18, size=n_normal)
        X_normal = np.column_stack([
            np.log1p(normal_rows),
            np.zeros(n_normal),
            normal_hours.astype(float),
            np.zeros(n_normal),
            rng.choice([0.65, 0.7, 0.8, 1.0], size=n_normal),
            rng.integers(1, 5, size=n_normal).astype(float),
        ])

        anom_rows = rng.integers(150, 520, size=n_anom)
        anom_hours = rng.choice([1, 2, 3, 22, 23], size=n_anom)
        X_anom = np.column_stack([
            np.log1p(anom_rows),
            np.ones(n_anom),
            anom_hours.astype(float),
            np.ones(n_anom),
            np.ones(n_anom),
            rng.integers(6, 15, size=n_anom).astype(float),
        ])

        X = np.vstack([X_normal, X_anom])
        y_true = np.concatenate([np.zeros(n_normal, dtype=int), np.ones(n_anom, dtype=int)])

        model = SimpleIsolationForest(n_trees=64, sample_size=128, random_state=42).fit(X)
        scores = model.score_samples(X)
        threshold = 0.58
        y_pred = (scores >= threshold).astype(int)

        tp = int(np.sum((y_true == 1) & (y_pred == 1)))
        fp = int(np.sum((y_true == 0) & (y_pred == 1)))
        fn = int(np.sum((y_true == 1) & (y_pred == 0)))
        tn = int(np.sum((y_true == 0) & (y_pred == 0)))

        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        fpr = fp / (fp + tn) if (fp + tn) else 0.0

        return {
            "model": "SimpleIsolationForest (NumPy, 64 trees)",
            "dataset": f"Labelled synthetic benchmark ({n_normal} normal, {n_anom} anomalous)",
            "threshold": threshold,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1_score": round(f1, 4),
            "false_positive_rate": round(fpr, 4),
            "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
            "mean_normal_score": round(float(np.mean(scores[:n_normal])), 4),
            "mean_anomaly_score": round(float(np.mean(scores[n_normal:])), 4),
            "evaluated_at": _utc_now().isoformat(),
            "review_note": "Prototype synthetic evaluation; human analyst review remains mandatory before enforcement.",
        }

    def get_summary(self) -> dict[str, Any]:
        incidents = self.list_incidents()
        conn = self._connect()
        try:
            total_events = int(conn.execute("SELECT COUNT(*) FROM security_events").fetchone()[0])
            manifests = int(conn.execute("SELECT COUNT(*) FROM export_manifests").fetchone()[0])
            contained = int(conn.execute("SELECT COUNT(*) FROM contained_actors WHERE active = 1").fetchone()[0])
            high_anomaly_events = int(conn.execute("SELECT COUNT(*) FROM security_events WHERE anomaly_score >= 0.6").fetchone()[0])
        finally:
            conn.close()
        return {
            "total_events": total_events,
            "anomalous_events": high_anomaly_events,
            "export_manifests": manifests,
            "contained_actors": contained,
            "total_incidents": len(incidents),
            "high_risk": sum(1 for i in incidents if i["risk_level"] == "HIGH"),
            "medium_risk": sum(1 for i in incidents if i["risk_level"] == "MEDIUM"),
            "open": sum(1 for i in incidents if i["status"] == "OPEN"),
            "investigating": sum(1 for i in incidents if i["status"] == "INVESTIGATING"),
            "contained": sum(1 for i in incidents if i["status"] == "CONTAINED"),
            "resolved": sum(1 for i in incidents if i["status"] in {"RESOLVED", "FALSE_POSITIVE"}),
            "risk_weights": RISK_WEIGHTS,
        }
