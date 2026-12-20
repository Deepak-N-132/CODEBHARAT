"""Exact identity matching for erasure discovery."""

import re
import sqlite3
from collections.abc import Mapping
from typing import Any


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def normalize_email(value: str) -> str:
    """Normalize email for case-insensitive exact matching."""
    return value.strip().casefold()


def normalize_phone(value: str) -> str:
    """Normalize common Indian phone formats without substring matching."""
    digits = re.sub(r"\D", "", value)
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits if len(digits) == 10 else ""


def _identity_fields(identity: str | Mapping[str, str]) -> dict[str, str]:
    if isinstance(identity, str):
        value = identity.strip()
        if not value:
            return {}
        if _EMAIL_RE.fullmatch(value):
            return {"email": value}
        if value.lower().startswith("user_") or _USER_ID_RE.fullmatch(value):
            return {"user_id": value}
        return {"phone": value}
    return {
        key: str(value).strip()
        for key, value in identity.items()
        if key in {"user_id", "email", "phone"} and value is not None
        and str(value).strip()
    }


def resolve_identity(
    identity: str | Mapping[str, str], connection: sqlite3.Connection
) -> dict[str, Any]:
    """Resolve provided identifiers to exactly one database user."""
    fields = _identity_fields(identity)
    if not fields:
        return {
            "status": "NOT_FOUND",
            "user_id": None,
            "match_type": "NO_MATCH",
            "confidence": "NONE",
            "evidence": [],
        }

    users = connection.execute(
        "SELECT id, email, phone FROM users"
    ).fetchall()
    matches: dict[str, list[tuple[str, bool]]] = {}

    for field, supplied in fields.items():
        field_matches: list[tuple[str, bool]] = []
        if field == "user_id":
            field_matches = [
                (str(user["id"]), True)
                for user in users
                if user["id"] == supplied
            ]
        elif field == "email":
            normalized = normalize_email(supplied)
            field_matches = [
                (str(user["id"]), user["email"] == supplied)
                for user in users
                if user["email"]
                and normalize_email(str(user["email"])) == normalized
            ]
        elif field == "phone":
            normalized = normalize_phone(supplied)
            if normalized:
                field_matches = [
                    (str(user["id"]), str(user["phone"]) == supplied)
                    for user in users
                    if user["phone"]
                    and normalize_phone(str(user["phone"])) == normalized
                ]
        matches[field] = field_matches

    candidates = {
        user_id for field_matches in matches.values()
        for user_id, _ in field_matches
    }
    if candidates and any(not field_matches for field_matches in matches.values()):
        return {
            "status": "AMBIGUOUS",
            "user_id": None,
            "match_type": "AMBIGUOUS_MATCH",
            "confidence": "LOW",
            "evidence": [
                {"attribute": field, "match_type": "CONFLICT"}
                for field, field_matches in matches.items()
                if not field_matches
            ],
        }
    if not candidates:
        return {
            "status": "NOT_FOUND",
            "user_id": None,
            "match_type": "NO_MATCH",
            "confidence": "NONE",
            "evidence": [],
        }
    if len(candidates) != 1 or any(
        len(field_matches) > 1 for field_matches in matches.values()
    ):
        return {
            "status": "AMBIGUOUS",
            "user_id": None,
            "match_type": "AMBIGUOUS_MATCH",
            "confidence": "LOW",
            "evidence": [
                {"attribute": field, "match_type": "AMBIGUOUS"}
                for field, field_matches in matches.items()
                if field_matches
            ],
        }

    user_id = next(iter(candidates))
    evidence = [
        {
            "attribute": field,
            "match_type": (
                "EXACT_MATCH"
                if any(match_id == user_id and exact for match_id, exact in field_matches)
                else "NORMALIZED_MATCH"
            ),
            "source_locator": f"database:users/{user_id}",
        }
        for field, field_matches in matches.items()
        if any(match_id == user_id for match_id, _ in field_matches)
    ]
    match_type = (
        "EXACT_MATCH"
        if any(item["match_type"] == "EXACT_MATCH" for item in evidence)
        else "NORMALIZED_MATCH"
    )
    return {
        "status": "MATCHED",
        "user_id": user_id,
        "match_type": match_type,
        "confidence": "HIGH",
        "evidence": evidence,
    }


def get_identity_values(
    user_id: str, connection: sqlite3.Connection
) -> dict[str, str]:
    """Read identity values for internal matching; never return them publicly."""
    row = connection.execute(
        "SELECT id, email, phone FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if row is None:
        return {"user_id": user_id}
    return {
        key: str(row[key])
        for key in ("id", "email", "phone")
        if row[key] is not None
    }
