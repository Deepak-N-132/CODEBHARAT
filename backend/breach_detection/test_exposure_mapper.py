import sqlite3

import pytest

from backend.breach_detection import exposure_mapper


def test_exposure_is_reported_as_potential_table_scope(tmp_path, monkeypatch):
    database_path = tmp_path / "seed.db"
    connection = sqlite3.connect(database_path)
    connection.execute(
        "CREATE TABLE users ("
        "id INTEGER, name TEXT, email TEXT, phone TEXT, dob TEXT, "
        "city TEXT, pincode TEXT, address TEXT)"
    )
    connection.execute(
        "INSERT INTO users VALUES (1, 'A', 'a@example.test', "
        "'555-0100', '1990-01-01', 'Town', '12345', '1 Main St')"
    )
    connection.commit()
    connection.close()

    monkeypatch.setattr(exposure_mapper, "DATABASE_PATH", database_path)

    result = exposure_mapper.map_exposure("users")

    assert result["exposure_scope"] == "ENTIRE_TABLE"
    assert result["affected_count"] == 1
    assert result["affected_user_ids"] == [1]
    assert (
        "do not verify individual rows or fields accessed"
        in result["scope_note"]
    )


def test_exposure_mapper_rejects_unsupported_table():
    with pytest.raises(ValueError, match="Unsupported export table"):
        exposure_mapper.map_exposure("credentials")
