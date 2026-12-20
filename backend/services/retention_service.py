
"""
Retention service for CodeBharat.

Records require an explicitly approved retention policy
before they can be automatically erased.
"""

from datetime import datetime, timezone
from typing import Any


# No approved retention policy has been supplied yet.
# Therefore, all record types require review.
RETENTION_RULES = {
    "orders": {
        "approved": False,
        "retain": True,
        "reason": "No approved retention policy configured. Manual review required."
    },
    "tickets": {
        "approved": False,
        "retain": True,
        "reason": "No approved retention policy configured. Manual review required."
    },
    "marketing_list": {
        "approved": False,
        "retain": True,
        "reason": "No approved retention policy configured. Manual review required."
    },
    "users": {
        "approved": False,
        "retain": True,
        "reason": "No approved retention policy configured. Manual review required."
    }
}


def classify_record(record_type: str, record: dict[str, Any]) -> dict[str, str]:
    """Classify a record using only explicitly approved retention rules."""

    rule = RETENTION_RULES.get(record_type)

    if rule is None:
        return {
            "decision": "REVIEW_REQUIRED",
            "record_type": record_type,
            "reason": "No retention rule exists for this record type."
        }

    if not rule["approved"]:
        return {
            "decision": "REVIEW_REQUIRED",
            "record_type": record_type,
            "reason": rule["reason"]
        }

    if rule["retain"]:
        return {
            "decision": "RETAIN",
            "record_type": record_type,
            "reason": rule["reason"]
        }

    return {
        "decision": "ERASE_ELIGIBLE",
        "record_type": record_type,
        "reason": rule["reason"]
    }


def create_retention_report(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate a retention decision report."""

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_records": len(records),
        "erase_eligible": 0,
        "retained": 0,
        "review_required": 0,
        "decisions": []
    }

    for record in records:
        record_type = record.get("record_type", "unknown")
        decision = classify_record(record_type, record)

        report["decisions"].append(decision)

        if decision["decision"] == "ERASE_ELIGIBLE":
            report["erase_eligible"] += 1
        elif decision["decision"] == "RETAIN":
            report["retained"] += 1
        else:
            report["review_required"] += 1

    return report


def identify_due_records(
    records: list[dict[str, Any]], as_of: datetime | None = None
) -> dict[str, Any]:
    """Identify explicitly dated review/expiry items without inventing periods."""
    now = as_of or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("as_of must include a timezone.")

    due_items = []
    failures = []
    for index, record in enumerate(records):
        date_value = record.get("review_at") or record.get("expires_at")
        if not date_value:
            continue
        try:
            due_at = datetime.fromisoformat(str(date_value).replace("Z", "+00:00"))
            if due_at.tzinfo is None:
                raise ValueError("date is missing a timezone")
        except ValueError:
            failures.append({
                "record_index": index,
                "status": "FAILED",
                "reason": "Review or expiry date is invalid.",
            })
            continue

        if due_at <= now:
            record_type = str(record.get("record_type", "unknown"))
            decision = classify_record(record_type, record)
            due_items.append({
                "record_index": index,
                "record_type": record_type,
                "due_at": due_at.isoformat(),
                "decision": decision["decision"],
                "reason": decision["reason"],
            })

    return {
        "generated_at": now.isoformat(),
        "due_count": len(due_items),
        "due_items": due_items,
        "failures": failures,
    }


def process_retention(
    records: list[dict[str, Any]],
    *,
    dry_run: bool = True,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Run a dry retention review; automatic processing stays disabled."""
    if not dry_run:
        raise RuntimeError(
            "Retention execution is disabled until approved policies and an "
            "execution adapter are configured."
        )

    due = identify_due_records(records, as_of=as_of)
    return {
        **due,
        "dry_run": True,
        "processed_count": 0,
        "simulated_notifications": [
            {
                "record_index": item["record_index"],
                "record_type": item["record_type"],
                "status": "SIMULATED",
                "reason": "Retention review is due; no data was changed.",
            }
            for item in due["due_items"]
        ],
        "processing_history": [{
            "started_at": due["generated_at"],
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "status": "DRY_RUN_WITH_FAILURES" if due["failures"] else "DRY_RUN",
        }],
    }
