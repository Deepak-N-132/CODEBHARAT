"""Factory creating ConsentService backed by SQLAlchemy or SQLite fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.config import DB_PATH
from backend.services.consent_service import ConsentService
from backend.services.sqlite_consent_repository import (
    DEFAULT_PURPOSE_FIELDS,
    SQLiteConsentRepository,
)


def create_consent_service(
    engine: Any = None,
    initialize_schema: bool = False,
    *,
    db_path: Path | None = None,
    audit_service: Any = None,
) -> ConsentService:
    """
    Build ConsentService using either a provided SQLAlchemy Engine
    or the built-in SQLiteConsentRepository (zero extra dependency fallback).
    """
    if engine is not None:
        from backend.services.consent_repository import SQLAlchemyConsentRepository

        if engine.dialect.name != "sqlite":
            raise ValueError("Consent service currently supports SQLite only.")
        repository = SQLAlchemyConsentRepository(engine)
        if initialize_schema:
            repository.create_tables()
        return ConsentService(
            repository=repository,
            purpose_fields=DEFAULT_PURPOSE_FIELDS,
        )

    repository = SQLiteConsentRepository(
        db_path=db_path or DB_PATH,
        audit_service=audit_service,
    )
    return ConsentService(
        repository=repository,
        purpose_fields=DEFAULT_PURPOSE_FIELDS,
    )
