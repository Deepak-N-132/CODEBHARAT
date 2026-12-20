
from __future__ import annotations

import hashlib
import json

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Column,
    DateTime,
    Index,
    Integer,
    JSON,
    MetaData,
    String,
    Table,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import NoSuchTableError

from backend.schemas.consent import ConsentPurpose, ConsentStatus
from backend.services.consent_service import (
    ConsentRecord,
    ConsentAuditEvent,
)


class SQLAlchemyConsentRepository:
    """
    SQLAlchemy repository for consent records and audit history.

    The Engine must be supplied by the application.
    This class does not create a separate database connection
    configuration or a second database.
    """

    def __init__(self, engine: Engine):
        self.engine = engine
        self.metadata = MetaData()

        # Reflect the existing seed application's users table.
        try:
            self.users = Table(
                "users",
                self.metadata,
                autoload_with=self.engine,
            )
        except NoSuchTableError as exc:
            raise RuntimeError(
                "The existing users table was not found. "
                "Check that the shared engine points to shop.db."
            ) from exc

        if "id" not in self.users.c:
            raise RuntimeError(
                "The users table does not contain the expected id column."
            )

        # Current consent state: one row per user and purpose.
        self.records = Table(
            "consent_records",
            self.metadata,
            Column("id", Integer, primary_key=True),
            Column("user_id", String(64), nullable=False),
            Column("purpose", String(50), nullable=False),
            Column("covered_fields", JSON, nullable=False),
            Column("status", String(20), nullable=False),
            Column("granted_at", DateTime(timezone=True)),
            Column("withdrawn_at", DateTime(timezone=True)),
            Column("created_at", DateTime(timezone=True), nullable=False),
            Column("updated_at", DateTime(timezone=True), nullable=False),
            Column("actor", String(100), nullable=False),
            Column("source", String(100), nullable=False),
            Index(
                "uq_consent_user_purpose",
                "user_id",
                "purpose",
                unique=True,
            ),
        )

        # Append-only consent event history.
        self.audit = Table(
            "consent_audit",
            self.metadata,
            Column("id", Integer, primary_key=True),
            Column("event_id", String(36), nullable=False, unique=True),
            Column("user_id", String(64), nullable=False),
            Column("purpose", String(50), nullable=False),
            Column("action", String(20), nullable=False),
            Column("fields", JSON, nullable=False),
            Column("previous_status", String(20), nullable=False),
            Column("new_status", String(20), nullable=False),
            Column("occurred_at", String(40), nullable=False),
            Column("actor", String(100), nullable=False),
            Column("source", String(100), nullable=False),
            Column("previous_hash", String(64)),
            Column("event_hash", String(64), nullable=False, unique=True),
        )

        Index(
            "ix_consent_audit_user_purpose",
            self.audit.c.user_id,
            self.audit.c.purpose,
        )

    def create_tables(self) -> None:
        """
        Create only the consent tables.

        Existing seed application tables are preserved.
        Call during application setup after database coordination.
        """
        self.records.create(self.engine, checkfirst=True)
        self.audit.create(self.engine, checkfirst=True)

    def user_exists(self, user_id: str) -> bool:
        """Check the real users table."""
        statement = (
            select(self.users.c.id)
            .where(self.users.c.id == user_id)
            .limit(1)
        )

        with self.engine.connect() as connection:
            result = connection.execute(statement).first()

        return result is not None

    def get_current(
        self,
        user_id: str,
        purpose: ConsentPurpose,
    ) -> ConsentRecord | None:
        """Retrieve the latest state for one user and purpose."""

        statement = select(self.records).where(
            self.records.c.user_id == user_id,
            self.records.c.purpose == purpose.value,
        )

        with self.engine.connect() as connection:
            row = connection.execute(statement).mappings().first()

        if row is None:
            return None

        return ConsentRecord(
            user_id=row["user_id"],
            purpose=ConsentPurpose(row["purpose"]),
            fields=tuple(row["covered_fields"]),
            status=ConsentStatus(row["status"]),
            updated_at=row["updated_at"],
            actor=row["actor"],
            source=row["source"],
        )

    @staticmethod
    def _event_payload(
        event: ConsentAuditEvent,
        previous_hash: str | None,
    ) -> dict[str, Any]:
        """Build a stable representation for hashing."""

        return {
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

    @staticmethod
    def _calculate_hash(payload: dict[str, Any]) -> str:
        """Calculate SHA-256 from canonical JSON."""

        canonical_json = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

        return hashlib.sha256(
            canonical_json.encode("utf-8")
        ).hexdigest()

    def save_transition(
        self,
        record: ConsentRecord,
        event: ConsentAuditEvent,
    ) -> None:
        """
        Save the current state and append its audit event
        in one database transaction.
        """

        with self.engine.begin() as connection:

            # Find the latest event hash for the global chain.
            latest_hash_query = (
                select(self.audit.c.event_hash)
                .order_by(self.audit.c.id.desc())
                .limit(1)
            )

            previous_hash = connection.execute(
                latest_hash_query
            ).scalar_one_or_none()

            payload = self._event_payload(
                event,
                previous_hash,
            )

            event_hash = self._calculate_hash(payload)

            now = record.updated_at

            existing = connection.execute(
                select(self.records).where(
                    self.records.c.user_id == record.user_id,
                    self.records.c.purpose == record.purpose.value,
                )
            ).mappings().first()

            record_values = {
                "user_id": record.user_id,
                "purpose": record.purpose.value,
                "covered_fields": list(record.fields),
                "status": record.status.value,
                "updated_at": now,
                "actor": record.actor,
                "source": record.source,
            }

            if record.status == ConsentStatus.GRANTED:
                record_values["granted_at"] = now
                record_values["withdrawn_at"] = None

            else:
                record_values["withdrawn_at"] = now

            if existing is None:
                record_values["created_at"] = now

                if record.status == ConsentStatus.WITHDRAWN:
                    record_values["granted_at"] = None

                connection.execute(
                    insert(self.records).values(**record_values)
                )

            else:
                connection.execute(
                    update(self.records)
                    .where(
                        self.records.c.user_id == record.user_id,
                        self.records.c.purpose == record.purpose.value,
                    )
                    .values(**record_values)
                )

            # Every transition gets a new audit row.
            connection.execute(
                insert(self.audit).values(
                    event_id=event.event_id,
                    user_id=event.user_id,
                    purpose=event.purpose.value,
                    action=event.action,
                    fields=sorted(event.fields),
                    previous_status=event.previous_status.value,
                    new_status=event.new_status.value,
                    occurred_at=event.occurred_at.isoformat(),
                    actor=event.actor,
                    source=event.source,
                    previous_hash=previous_hash,
                    event_hash=event_hash,
                )
            )

    def get_audit_history(
        self,
        user_id: str,
    ) -> list[dict[str, Any]]:
        """Return consent events for one user in chronological order."""

        statement = (
            select(self.audit)
            .where(self.audit.c.user_id == user_id)
            .order_by(self.audit.c.id.asc())
        )

        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()

        return [dict(row) for row in rows]

    def verify_audit_chain(self) -> bool:
        """
        Verify the complete consent audit hash chain.

        Returns False if an event was modified, removed from
        the chain, or has an unexpected previous hash.
        """

        statement = (
            select(self.audit)
            .order_by(self.audit.c.id.asc())
        )

        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()

        expected_previous_hash = None

        for row in rows:

            if row["previous_hash"] != expected_previous_hash:
                return False

            payload = {
                "event_id": row["event_id"],
                "user_id": row["user_id"],
                "purpose": row["purpose"],
                "action": row["action"],
                "fields": sorted(row["fields"]),
                "previous_status": row["previous_status"],
                "new_status": row["new_status"],
                "occurred_at": row["occurred_at"],
                "actor": row["actor"],
                "source": row["source"],
                "previous_hash": row["previous_hash"],
            }

            calculated_hash = self._calculate_hash(payload)

            if calculated_hash != row["event_hash"]:
                return False

            expected_previous_hash = row["event_hash"]

        return True
