"""Isolated tests for safe, preview-first erasure requests."""

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from backend import config
from backend.services import erasure_service, lineage_service
from backend.services.identity_service import resolve_identity
from backend.services.retention_service import process_retention


@pytest.fixture
def isolated_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_root = tmp_path / "synthetic-store"
    data_root.mkdir()
    data_path = data_root / "data"
    for folder in ("backups", "cache", "exports", "analytics"):
        (data_path / folder).mkdir(parents=True)
    log_path = data_root / "logs"
    log_path.mkdir()
    database_path = data_root / "shop.db"

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY, name TEXT, email TEXT, phone TEXT, dob TEXT,
            city TEXT, pincode TEXT, address TEXT, created_at TEXT
        );
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id),
            item TEXT, amount INTEGER, status TEXT, ship_address TEXT,
            ship_phone TEXT, created_at TEXT
        );
        CREATE TABLE tickets (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id),
            subject TEXT, message TEXT, created_at TEXT
        );
        CREATE TABLE marketing_list (
            email TEXT, name TEXT, phone TEXT, segment TEXT
        );
        """
    )
    connection.executemany(
        "INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                "user_402", "Ananya Kulkarni", "ananya@example.test",
                "9999912402", "1998-06-14", "Hubballi", "580020",
                "12, 4th Cross", "2025-01-01",
            ),
            (
                "user_403", "Sample User", "sample@example.test",
                "8888812403", "1999-01-01", "Dharwad", "580001",
                "2, Main Road", "2025-01-02",
            ),
        ],
    )
    connection.execute(
        "INSERT INTO orders VALUES (1, 'user_402', 'Book', 100, 'delivered', "
        "'12, 4th Cross', '+91 99999 12402', '2026-01-01')"
    )
    connection.execute(
        "INSERT INTO tickets VALUES (1, 'user_402', 'Support', "
        "'Call 9999912402', '2026-01-02')"
    )
    connection.execute(
        "INSERT INTO marketing_list VALUES "
        "('ananya@example.test', 'Ananya', '9999912402', 'offers')"
    )
    connection.commit()
    connection.close()

    json_documents = {
        "backups/users.json": [
            {"id": "user_402", "email": "ananya@example.test"},
            {"id": "user_403", "email": "sample@example.test"},
        ],
        "cache/session_cache.json": {
            "user_402": {"name": "Ananya", "email": "ananya@example.test"},
            "user_403": {"name": "Sample", "email": "sample@example.test"},
        },
        "exports/orders.json": [
            {"user_id": "user_402", "ship_phone": "+91 99999 12402"},
            {"user_id": "user_403", "ship_phone": "8888812403"},
        ],
        "analytics/events.json": [
            {"user": "user_402", "phone": "099999-12402"},
            {"user": "user_403", "phone": "088888-12403"},
        ],
    }
    for relative_path, document in json_documents.items():
        file_path = data_path / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    (log_path / "app.log").write_text(
        "2026-01-01 INFO user=user_402 phone=+91 99999 12402 "
        "email=ananya@example.test\n"
        "2026-01-01 INFO user=user_403 phone=8888812403\n",
        encoding="utf-8",
    )
    (log_path / "access.log").write_text(
        "2026-01-01 GET /api/users/user_402\n"
        "2026-01-01 GET /api/users/user_4020\n"
        "2026-01-01 GET /api/users/user_403\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(config, "DATA_ROOT", data_root)
    monkeypatch.setattr(lineage_service, "DATA_ROOT", data_root)
    monkeypatch.setattr(lineage_service, "DB_PATH", database_path)
    monkeypatch.setattr(lineage_service, "DATA_PATH", data_path)
    monkeypatch.setattr(lineage_service, "LOG_PATH", log_path)
    monkeypatch.setattr(erasure_service, "DB_PATH", database_path)
    monkeypatch.setattr(
        erasure_service, "REQUEST_DB_PATH", data_root / ".erasure_requests.sqlite3"
    )
    return data_root


def _source_hashes(data_root: Path) -> dict[str, str]:
    sources = [data_root / "shop.db"]
    sources.extend((data_root / "data").rglob("*.json"))
    sources.extend((data_root / "logs").glob("*.log"))
    return {
        path.relative_to(data_root).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in sources
    }


def test_identity_resolution_uses_exact_normalized_email_and_phone(
    isolated_store: Path,
) -> None:
    connection = erasure_service.get_data_connection()
    try:
        email = resolve_identity(
            {"email": "ANANYA@EXAMPLE.TEST"}, connection
        )
        phone = resolve_identity(
            {"phone": "+91 99999 12402"}, connection
        )
    finally:
        connection.close()

    assert email["status"] == "MATCHED"
    assert email["match_type"] == "NORMALIZED_MATCH"
    assert email["user_id"] == "user_402"
    assert phone["status"] == "MATCHED"
    assert phone["user_id"] == "user_402"


def test_lineage_finds_database_json_and_log_locations(isolated_store: Path) -> None:
    result = lineage_service.find_user_lineage({"user_id": "user_402"})

    locations = {item["location"] for item in result["lineage"]}
    assert result["status"] == "MATCHED"
    assert result["locations_found"] == 10
    assert {
        "database:users",
        "database:orders",
        "database:tickets",
        "database:marketing_list",
        "json:data/backups/users.json",
        "json:data/cache/session_cache.json",
        "json:data/exports/orders.json",
        "json:data/analytics/events.json",
        "log:app.log",
        "log:access.log",
    } <= locations
    access_log = next(
        item for item in result["lineage"] if item["location"] == "log:access.log"
    )
    assert access_log["records_found"] == 1
    assert "ananya@example.test" not in json.dumps(result)
    assert "9999912402" not in json.dumps(result)


def test_unrelated_user_has_independent_lineage(isolated_store: Path) -> None:
    result = lineage_service.find_user_lineage({"user_id": "user_403"})
    assert result["status"] == "MATCHED"
    assert all(
        item["records_found"] >= 1
        for item in result["lineage"]
        if item["record_type"] in {"users", "orders", "tickets"}
    )
    assert "ananya@example.test" not in json.dumps(result)


def test_preview_is_read_only_and_request_creation_is_idempotent(
    isolated_store: Path,
) -> None:
    before = _source_hashes(isolated_store)
    first = erasure_service.create_erasure_request(
        {"user_id": "user_402"},
        requested_by="operator_1",
        reason="Email ananya@example.test; phone +91 99999 12402",
        idempotency_key="demo-request-402",
    )
    duplicate = erasure_service.create_erasure_request(
        {"user_id": "user_402"},
        requested_by="operator_1",
        idempotency_key="demo-request-402",
    )
    preview = erasure_service.preview_erasure_request(first["request_id"])
    after = _source_hashes(isolated_store)

    assert first["request_id"] == duplicate["request_id"]
    assert "ananya@example.test" not in first["reason"]
    assert "99999 12402" not in first["reason"]
    assert preview["preview"]["execution_allowed"] is False
    assert preview["preview"]["policy_status"] == "REVIEW_REQUIRED"
    assert before == after


def test_no_match_and_conflicting_identity_do_not_create_requests(
    isolated_store: Path,
) -> None:
    missing = erasure_service.create_erasure_request(
        {"email": "nobody@example.test"}, requested_by="operator_1"
    )
    conflict = erasure_service.create_erasure_request(
        {
            "user_id": "user_402",
            "email": "sample@example.test",
        },
        requested_by="operator_1",
    )

    assert missing["status"] == "NOT_FOUND"
    assert conflict["status"] == "AMBIGUOUS"


def test_original_seed_app_is_rejected_as_a_storage_target(
    isolated_store: Path,
) -> None:
    with pytest.raises(ValueError):
        config.resolve_data_path(config.ORIGINAL_SEED_APP / "shop.db")


def test_duplicate_normalized_phone_is_ambiguous(
    isolated_store: Path,
) -> None:
    connection = sqlite3.connect(erasure_service.DB_PATH)
    connection.execute(
        "INSERT INTO users (id, email, phone) VALUES (?, ?, ?)",
        ("user_999", "duplicate@example.test", "099999-12402"),
    )
    connection.commit()
    connection.close()

    result = erasure_service.create_erasure_request(
        {"phone": "+91 99999 12402"}, requested_by="operator_1"
    )
    assert result["status"] == "AMBIGUOUS"


def test_explicit_authorization_does_not_bypass_missing_policy(
    isolated_store: Path,
) -> None:
    request = erasure_service.create_erasure_request(
        {"user_id": "user_402"}, requested_by="operator_1"
    )
    erasure_service.preview_erasure_request(request["request_id"])
    before = _source_hashes(isolated_store)

    with pytest.raises(erasure_service.RequestConflictError):
        erasure_service.authorize_and_execute(
            request["request_id"],
            authorized_by="operator_2",
            confirm_request_id="wrong-id",
        )

    result = erasure_service.authorize_and_execute(
        request["request_id"],
        authorized_by="operator_2",
        confirm_request_id=request["request_id"],
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["execution_started_at"] is None
    assert before == _source_hashes(isolated_store)
    with pytest.raises(erasure_service.RequestConflictError):
        erasure_service.get_erasure_certificate(request["request_id"])


def test_malformed_json_is_reported_and_blocks_authorization(
    isolated_store: Path,
) -> None:
    malformed = isolated_store / "data" / "analytics" / "malformed.json"
    malformed.write_text("{", encoding="utf-8")
    request = erasure_service.create_erasure_request(
        {"user_id": "user_402"}, requested_by="operator_1"
    )

    preview = erasure_service.preview_erasure_request(request["request_id"])
    result = erasure_service.authorize_and_execute(
        request["request_id"],
        authorized_by="operator_2",
        confirm_request_id=request["request_id"],
    )

    assert any(item["location"].endswith("malformed.json")
               for item in preview["preview"]["failures"])
    assert result["status"] == "REVIEW_REQUIRED"


def test_foreign_keys_remain_enabled_and_retention_dry_run_is_non_mutating(
    isolated_store: Path,
) -> None:
    connection = erasure_service.get_data_connection()
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()

    before = _source_hashes(isolated_store)
    report = process_retention(
        [{"record_type": "orders", "review_at": "2020-01-01T00:00:00+00:00"}]
    )

    assert report["dry_run"] is True
    assert report["processed_count"] == 0
    assert report["due_items"][0]["decision"] == "REVIEW_REQUIRED"
    assert before == _source_hashes(isolated_store)
    with pytest.raises(RuntimeError):
        process_retention([], dry_run=False)
