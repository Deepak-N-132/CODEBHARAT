"""Regex and schema-first PII discovery, data inventory, and graph-based data lineage."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from backend.config import DATA_PATH, DATA_ROOT, DB_PATH, LOG_PATH, resolve_data_path
from backend.services.lineage_service import find_user_lineage

# Regex & schema rules (PDF §7: regex/schema rules first, no unvalidated black-box NLP).
PII_SCHEMA_RULES: dict[str, tuple[str, str]] = {
    "name": ("FULL_NAME", "MEDIUM"),
    "email": ("EMAIL", "HIGH"),
    "phone": ("PHONE_NUMBER", "HIGH"),
    "ship_phone": ("PHONE_NUMBER", "HIGH"),
    "phone_hash_hint": ("PHONE_NUMBER", "HIGH"),
    "dob": ("DATE_OF_BIRTH", "HIGH"),
    "address": ("STREET_ADDRESS", "HIGH"),
    "ship_address": ("STREET_ADDRESS", "HIGH"),
    "city": ("CITY", "LOW"),
    "pincode": ("POSTAL_CODE", "MEDIUM"),
    "message": ("FREE_TEXT_PII_RISK", "MEDIUM"),
    "subject": ("SUPPORT_METADATA", "LOW"),
    "user_id": ("SUBJECT_IDENTIFIER", "MEDIUM"),
    "user": ("SUBJECT_IDENTIFIER", "MEDIUM"),
    "id": ("SUBJECT_IDENTIFIER", "MEDIUM"),
}

PII_VALUE_REGEXES: dict[str, re.Pattern[str]] = {
    "EMAIL": re.compile(r"(?i)(?<![\w.+-])[^@\s]+@[^@\s]+\.[^@\s]+"),
    "PHONE_NUMBER": re.compile(r"(?<!\d)(?:\+91[\s-]?)?0?\d{5}[\s-]?\d{5}(?!\d)"),
    "POSTAL_CODE": re.compile(r"\b[1-9]\d{5}\b"),
    "DATE_OF_BIRTH": re.compile(r"\b(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b"),
    "IP_ADDRESS": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
}


def _classify_sample_values(values: list[str]) -> list[str]:
    detected: set[str] = set()
    for val in values:
        text = str(val)
        for label, pattern in PII_VALUE_REGEXES.items():
            if pattern.search(text):
                detected.add(label)
    return sorted(detected)


def discover_data_inventory() -> dict[str, Any]:
    """Scan configured SQLite tables, JSON layers, and log files to produce a PII inventory."""
    sources: list[dict[str, Any]] = []
    pii_type_counts: dict[str, int] = {}
    total_records = 0

    def _bump(pii_types: list[str]) -> None:
        for p in pii_types:
            pii_type_counts[p] = pii_type_counts.get(p, 0) + 1

    # 1. SQLite tables
    try:
        db_path = resolve_data_path(DB_PATH)
        if db_path.is_file():
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            try:
                tables = [
                    r["name"]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                    ).fetchall()
                ]
                for tbl in tables:
                    if tbl.startswith("consent_"):
                        continue
                    cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()]
                    count = int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
                    sample_rows = conn.execute(f"SELECT * FROM {tbl} LIMIT 25").fetchall()
                    detected_fields: list[dict[str, Any]] = []
                    source_pii_types: set[str] = set()
                    for col in cols:
                        schema_hit = PII_SCHEMA_RULES.get(col.lower())
                        samples = [str(r[col]) for r in sample_rows if r[col] is not None]
                        regex_hits = _classify_sample_values(samples)
                        if schema_hit or regex_hits:
                            labels = sorted({*( [schema_hit[0]] if schema_hit else [] ), *regex_hits})
                            sensitivity = schema_hit[1] if schema_hit else "MEDIUM"
                            source_pii_types.update(labels)
                            detected_fields.append({
                                "field": col,
                                "pii_types": labels,
                                "sensitivity": sensitivity,
                                "detection_method": "schema+regex" if (schema_hit and regex_hits) else ("schema" if schema_hit else "regex"),
                            })
                    _bump(sorted(source_pii_types))
                    total_records += count
                    sources.append({
                        "source_id": f"database:{tbl}",
                        "layer": "Primary Database (SQLite)",
                        "location": f"database:{tbl}",
                        "record_type": tbl,
                        "record_count": count,
                        "pii_types": sorted(source_pii_types),
                        "fields": detected_fields,
                        "mutable": tbl in {"users", "marketing_list", "tickets"},
                        "retention_policy": (
                            "LEGAL_HOLD_7Y" if tbl == "orders"
                            else "ANONYMIZE_ON_ERASURE" if tbl == "tickets"
                            else "ERASABLE" if tbl in {"users", "marketing_list"}
                            else "REVIEW_REQUIRED"
                        ),
                    })
            finally:
                conn.close()
    except (OSError, sqlite3.Error, ValueError) as exc:
        sources.append({
            "source_id": "database:error",
            "layer": "Primary Database (SQLite)",
            "location": "database",
            "record_type": "error",
            "record_count": 0,
            "pii_types": [],
            "fields": [],
            "error": str(exc),
        })

    # 2. JSON data layers
    for folder, layer_name, policy in (
        ("analytics", "Analytics Events (JSON)", "ERASABLE"),
        ("cache", "Session Cache (JSON)", "ERASABLE"),
        ("exports", "Data Exports (JSON)", "ERASABLE_WITH_REDACTION"),
        ("backups", "Backups (JSON)", "IMMUTABLE_BACKUP_EXCEPTION"),
    ):
        try:
            folder_path = resolve_data_path(DATA_PATH / folder)
        except ValueError:
            continue
        if not folder_path.exists():
            continue
        files = sorted(folder_path.glob("*.json"))
        folder_records = 0
        folder_pii: set[str] = set()
        sample_fields: dict[str, set[str]] = {}
        for fp in files:
            try:
                safe_fp = resolve_data_path(fp)
                content = json.loads(safe_fp.read_text(encoding="utf-8"))
                if isinstance(content, list):
                    folder_records += len(content)
                    samples = content[:10]
                elif isinstance(content, dict):
                    folder_records += len(content)
                    samples = list(content.values())[:10]
                else:
                    samples = []
                for obj in samples:
                    if isinstance(obj, dict):
                        for k, v in obj.items():
                            schema_hit = PII_SCHEMA_RULES.get(k.lower())
                            rx_hits = _classify_sample_values([str(v)]) if v is not None else []
                            if schema_hit or rx_hits:
                                labels = {*( [schema_hit[0]] if schema_hit else [] ), *rx_hits}
                                folder_pii.update(labels)
                                sample_fields.setdefault(k, set()).update(labels)
            except (OSError, json.JSONDecodeError, ValueError):
                continue

        _bump(sorted(folder_pii))
        total_records += folder_records
        sources.append({
            "source_id": f"json:{folder}",
            "layer": layer_name,
            "location": f"data/{folder}/ ({len(files)} file{'s' if len(files) != 1 else ''})",
            "file_count": len(files),
            "record_type": folder,
            "record_count": folder_records,
            "pii_types": sorted(folder_pii),
            "fields": [
                {
                    "field": k,
                    "pii_types": sorted(v),
                    "sensitivity": PII_SCHEMA_RULES.get(k.lower(), ("", "MEDIUM"))[1],
                    "detection_method": "schema+regex",
                }
                for k, v in sorted(sample_fields.items())
            ],
            "mutable": folder != "backups",
            "retention_policy": policy,
        })

    # 3. Log files
    try:
        log_dir = resolve_data_path(LOG_PATH)
        if log_dir.exists():
            for lp in sorted(log_dir.glob("*.log")):
                safe_lp = resolve_data_path(lp)
                lines = safe_lp.read_text(encoding="utf-8", errors="replace").splitlines()
                found_types = set(_classify_sample_values(lines[:150]))
                if any("user=" in ln or "user_" in ln for ln in lines[:150]):
                    found_types.add("SUBJECT_IDENTIFIER")
                _bump(sorted(found_types))
                total_records += len(lines)
                sources.append({
                    "source_id": f"log:{lp.name}",
                    "layer": "Application & Access Logs",
                    "location": f"logs/{lp.name}",
                    "record_type": "logs",
                    "record_count": len(lines),
                    "pii_types": sorted(found_types),
                    "fields": [
                        {"field": t, "pii_types": [t], "sensitivity": "HIGH" if t in {"EMAIL", "PHONE_NUMBER"} else "MEDIUM", "detection_method": "regex"}
                        for t in sorted(found_types)
                    ],
                    "mutable": False,
                    "retention_policy": "APPEND_ONLY_LOG_RETENTION",
                })
    except (OSError, ValueError):
        pass

    return {
        "data_root": str(DATA_ROOT.name),
        "total_sources": len(sources),
        "total_records_scanned": total_records,
        "pii_type_distribution": [
            {"pii_type": k, "source_count": v}
            for k, v in sorted(pii_type_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "sources": sources,
    }


def build_lineage_graph(user_id: str) -> dict[str, Any]:
    """Build a graph representation (nodes + edges) of a data subject's lineage."""
    lineage = find_user_lineage({"user_id": user_id})
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    subject_node_id = f"subject:{user_id}"
    nodes.append({
        "id": subject_node_id,
        "label": user_id,
        "type": "SUBJECT",
        "group": "subject",
        "records": 1,
        "status": lineage["status"],
    })

    # Layer hub nodes
    layer_hubs = {
        "database": ("hub:database", "SQLite Database", "SYSTEM"),
        "json": ("hub:json", "JSON Data Lakes", "DERIVED_STORE"),
        "log": ("hub:log", "System Logs", "LOG_STORE"),
    }
    added_hubs: set[str] = set()

    for item in lineage["lineage"]:
        loc: str = item["location"]
        prefix = loc.split(":", 1)[0] if ":" in loc else "other"
        hub_id, hub_label, hub_type = layer_hubs.get(prefix, ("hub:other", "Other Storage", "DERIVED_STORE"))
        if hub_id not in added_hubs:
            added_hubs.add(hub_id)
            nodes.append({
                "id": hub_id,
                "label": hub_label,
                "type": hub_type,
                "group": prefix,
                "records": 0,
            })
            edges.append({
                "from": subject_node_id,
                "to": hub_id,
                "label": "stored_in" if prefix == "database" else "copied_to",
            })

        short_label = loc.split(":", 1)[-1]
        if "/" in short_label:
            short_label = short_label.split("/")[-1]
        policy = _policy_for_record_type(item["record_type"])
        nodes.append({
            "id": loc,
            "label": short_label,
            "type": item["record_type"].upper(),
            "group": prefix,
            "records": item["records_found"],
            "retention_policy": policy["action"],
            "retention_reason": policy["reason"],
            "location": loc,
        })
        edges.append({
            "from": hub_id,
            "to": loc,
            "label": f"{item['records_found']} record{'s' if item['records_found'] != 1 else ''}",
            "records": item["records_found"],
        })

    return {
        "user_id": user_id,
        "status": lineage["status"],
        "locations_found": lineage["locations_found"],
        "total_records_matched": sum(i["records_found"] for i in lineage["lineage"]),
        "failures": lineage["failures"],
        "nodes": nodes,
        "edges": edges,
        "locations": [
            {
                **item,
                "policy_action": _policy_for_record_type(item["record_type"])["action"],
                "policy_reason": _policy_for_record_type(item["record_type"])["reason"],
            }
            for item in lineage["lineage"]
        ],
    }


def _policy_for_record_type(record_type: str) -> dict[str, str]:
    mapping = {
        "users": {"action": "ANONYMIZE", "reason": "Replace direct PII with tombstones while preserving FK integrity for statutory orders."},
        "marketing_list": {"action": "DELETE", "reason": "No statutory retention applies; remove marketing profile immediately."},
        "orders": {"action": "RETAIN_EXCEPTION", "reason": "Statutory tax/accounting retention (7 years); contact fields pseudonymized."},
        "tickets": {"action": "ANONYMIZE", "reason": "Retain ticket metadata for QA; redact PII inside subject/message text."},
        "analytics": {"action": "DELETE", "reason": "Remove user-linked telemetry events from JSON analytics stores."},
        "cache": {"action": "DELETE", "reason": "Purge active session cache entries containing PII."},
        "exports": {"action": "REDACT", "reason": "Mask shipping phone and address in exported JSON snapshots."},
        "backups": {"action": "RETAIN_EXCEPTION", "reason": "Immutable backup snapshot; deletion scheduled upon backup rotation expiry."},
        "logs": {"action": "RETAIN_EXCEPTION", "reason": "Append-only security/audit log retained for forensic integrity."},
    }
    return mapping.get(record_type, {"action": "REVIEW_REQUIRED", "reason": "Manual policy review required."})
