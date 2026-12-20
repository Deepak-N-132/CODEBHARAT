"""Read-only discovery of exact user references in configured storage."""

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from backend.config import DATA_PATH, DATA_ROOT, DB_PATH, LOG_PATH, resolve_data_path
from backend.services.identity_service import (
    get_identity_values,
    normalize_email,
    normalize_phone,
    resolve_identity,
)


_JSON_FOLDERS = ("backups", "cache", "exports", "analytics")
_PHONE_TOKEN_RE = re.compile(r"(?<!\d)\+?\d[\d ()-]{7,}\d(?!\d)")
_EMAIL_TOKEN_RE = re.compile(r"(?<![\w.+-])[^@\s]+@[^@\s]+\.[^@\s]+")


def _value_matches(value: Any, identifiers: dict[str, str]) -> bool:
    if not isinstance(value, str):
        return False
    if value == identifiers.get("id"):
        return True
    if "email" in identifiers and "@" in value:
        return normalize_email(value) == normalize_email(identifiers["email"])
    if "phone" in identifiers and any(character.isdigit() for character in value):
        return normalize_phone(value) == normalize_phone(identifiers["phone"])
    return False


def _matching_json_records(value: Any, identifiers: dict[str, str]) -> int:
    """Count matching JSON objects, including cache entries keyed by user ID."""
    if isinstance(value, dict):
        direct_match = any(
            _value_matches(str(key), identifiers) or _value_matches(child, identifiers)
            for key, child in value.items()
            if not isinstance(child, (dict, list))
        )
        matched = direct_match or any(
            key == identifiers.get("id") for key in value
        )
        return int(matched) + sum(
            _matching_json_records(child, identifiers)
            for child in value.values()
            if isinstance(child, (dict, list))
        )
    if isinstance(value, list):
        return sum(_matching_json_records(item, identifiers) for item in value)
    return 0


def _matching_log_line(line: str, identifiers: dict[str, str]) -> bool:
    user_id = identifiers.get("id")
    if user_id and re.search(
        rf"(?<![A-Za-z0-9_-]){re.escape(user_id)}(?![A-Za-z0-9_-])",
        line,
    ):
        return True
    email = identifiers.get("email")
    if email and any(
        normalize_email(token) == normalize_email(email)
        for token in _EMAIL_TOKEN_RE.findall(line)
    ):
        return True
    phone = identifiers.get("phone")
    return bool(
        phone and any(
            normalize_phone(token) == normalize_phone(phone)
            for token in _PHONE_TOKEN_RE.findall(line)
        )
    )


def find_user_lineage(identity: str | dict[str, str]) -> dict[str, Any]:
    """Find exact identity references across database, JSON, and logs.

    The public report contains counts and source locators, not raw email or phone
    values. Read/parse failures are surfaced in ``failures``.
    """
    lineage: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    try:
        database_path = resolve_data_path(DB_PATH)
    except ValueError as error:
        return {
            "status": "FAILED",
            "user_id": None,
            "match_type": "NO_MATCH",
            "confidence": "NONE",
            "locations_found": 0,
            "lineage": [],
            "failures": [{
                "location": "database",
                "error": f"Database path rejected ({type(error).__name__}).",
            }],
        }

    if not database_path.is_file():
        return {
            "status": "FAILED",
            "user_id": None,
            "match_type": "NO_MATCH",
            "confidence": "NONE",
            "locations_found": 0,
            "lineage": [],
            "failures": [{"location": "database", "error": "Database unavailable."}],
        }

    connection = None
    try:
        connection = sqlite3.connect(database_path)
        connection.row_factory = sqlite3.Row
        resolution = resolve_identity(identity, connection)
        if resolution["status"] != "MATCHED":
            return {
                **resolution,
                "locations_found": 0,
                "lineage": [],
                "failures": [],
            }

        user_id = resolution["user_id"]
        identifiers = get_identity_values(user_id, connection)
        queries = {
            "users": ("SELECT COUNT(*) FROM users WHERE id = ?", (user_id,)),
            "orders": ("SELECT COUNT(*) FROM orders WHERE user_id = ?", (user_id,)),
            "tickets": ("SELECT COUNT(*) FROM tickets WHERE user_id = ?", (user_id,)),
            "marketing_list": (
                "SELECT COUNT(*) FROM marketing_list WHERE lower(email) = lower(?)",
                (identifiers.get("email", ""),),
            ),
        }
        for table, (query, parameters) in queries.items():
            count = int(connection.execute(query, parameters).fetchone()[0])
            if count:
                lineage.append({
                    "location": f"database:{table}",
                    "record_type": table,
                    "records_found": count,
                    "match_type": resolution["match_type"],
                    "confidence": resolution["confidence"],
                    "source_locator": f"database:{table}",
                })
    except (OSError, sqlite3.Error) as error:
        failures.append({
            "location": "database",
            "error": f"Database scan failed ({type(error).__name__}).",
        })
        resolution = {
            "status": "FAILED",
            "user_id": None,
            "match_type": "NO_MATCH",
            "confidence": "NONE",
            "evidence": [],
        }
        identifiers = {}
    finally:
        if connection is not None:
            connection.close()

    if resolution["status"] == "MATCHED":
        for folder in _JSON_FOLDERS:
            try:
                folder_path = resolve_data_path(DATA_PATH / folder)
            except ValueError as error:
                failures.append({
                    "location": f"json:{folder}",
                    "error": f"Directory path rejected ({type(error).__name__}).",
                })
                continue
            if not folder_path.exists():
                continue
            try:
                files = sorted(folder_path.glob("*.json"))
            except OSError as error:
                failures.append({
                    "location": f"json:{folder}",
                    "error": f"Directory scan failed ({type(error).__name__}).",
                })
                continue

            for file_path in files:
                try:
                    safe_file = resolve_data_path(file_path)
                    with safe_file.open(encoding="utf-8") as file:
                        content = json.load(file)
                    count = _matching_json_records(content, identifiers)
                    if count:
                        relative = safe_file.relative_to(DATA_ROOT).as_posix()
                        lineage.append({
                            "location": f"json:{relative}",
                            "record_type": folder,
                            "records_found": count,
                            "match_type": resolution["match_type"],
                            "confidence": resolution["confidence"],
                            "source_locator": f"json:{relative}",
                        })
                except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
                    failures.append({
                        "location": f"json:{folder}/{file_path.name}",
                        "error": f"File scan failed ({type(error).__name__}).",
                    })

        try:
            log_path = resolve_data_path(LOG_PATH)
        except ValueError as error:
            log_path = None
            failures.append({
                "location": "logs",
                "error": f"Directory path rejected ({type(error).__name__}).",
            })
        if log_path is not None and log_path.exists():
            try:
                log_files = sorted(log_path.glob("*.log"))
            except OSError as error:
                log_files = []
                failures.append({
                    "location": "logs",
                    "error": f"Directory scan failed ({type(error).__name__}).",
                })
            for file_path in log_files:
                try:
                    safe_file = resolve_data_path(file_path)
                    with safe_file.open(encoding="utf-8") as file:
                        count = sum(
                            1 for line in file
                            if _matching_log_line(line, identifiers)
                        )
                    if count:
                        lineage.append({
                            "location": f"log:{safe_file.name}",
                            "record_type": "logs",
                            "records_found": count,
                            "match_type": resolution["match_type"],
                            "confidence": resolution["confidence"],
                            "source_locator": f"log:{safe_file.name}",
                        })
                except (OSError, UnicodeError, ValueError) as error:
                    failures.append({
                        "location": f"log:{file_path.name}",
                        "error": f"File scan failed ({type(error).__name__}).",
                    })

    return {
        "status": "FAILED" if failures else resolution["status"],
        "user_id": resolution.get("user_id"),
        "match_type": resolution["match_type"],
        "confidence": resolution["confidence"],
        "evidence": resolution.get("evidence", []),
        "locations_found": len(lineage),
        "lineage": lineage,
        "failures": failures,
    }
