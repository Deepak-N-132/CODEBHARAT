
import sqlite3
from pathlib import Path

from backend.config import DB_PATH


# Resolve the database path via shared configuration (defaults to test_seed_app/shop.db).
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = DB_PATH


# Personal and potentially sensitive fields by table.
EXPOSURE_FIELDS = {
    "users": [
        "name",
        "email",
        "phone",
        "dob",
        "city",
        "pincode",
        "address",
    ],
    "orders": [
        "user_id",
        "ship_address",
        "ship_phone",
    ],
    "tickets": [
        "user_id",
        "subject",
        "message",
    ],
}


def map_exposure(table_name):

    allowed_tables = {"users", "orders", "tickets"}

    if table_name not in allowed_tables:
        raise ValueError("Unsupported export table")

    db_path = Path(DB_PATH) if DB_PATH.is_file() else DATABASE_PATH
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row

    try:
        cursor = connection.cursor()

        cursor.execute(f"SELECT * FROM {table_name}")
        records = cursor.fetchall()

        columns = [column[0] for column in cursor.description]

        exposed_fields = [
            field
            for field in EXPOSURE_FIELDS[table_name]
            if field in columns
        ]

        affected_users = []

        for record in records:

            if table_name == "users":
                user_id = record["id"]
            else:
                user_id = record["user_id"]

            if user_id is not None:
                affected_users.append(user_id)

        unique_user_ids = sorted(set(affected_users))

        return {
            "table": table_name,
            "affected_count": len(unique_user_ids),
            "affected_user_ids": unique_user_ids,
            "exposed_fields": exposed_fields,
            "exposure_scope": "ENTIRE_TABLE",
            "scope_note": (
                "The seed application exports the entire selected table. "
                "The count and listed IDs describe potential table-level "
                "exposure only; the logs contain no export manifest and do "
                "not verify individual rows or fields accessed. Ticket "
                "messages are potentially sensitive free text; their content "
                "was not assessed."
            ),
        }

    finally:
        connection.close()


if __name__ == "__main__":

    for table in ["users", "orders", "tickets"]:

        result = map_exposure(table)

        print("\n===== DATA EXPOSURE ANALYSIS =====")
        print("Exported table:", result["table"])
        print("Affected users:", result["affected_count"])
        print("Exposure scope:", result["exposure_scope"])

        print("\nPotentially exposed fields:")

        for field in result["exposed_fields"]:
            print("-", field)

        print("\nFirst 10 affected user IDs:")

        for user_id in result["affected_user_ids"][:10]:
            print(user_id)
