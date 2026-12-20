
import shutil
from pathlib import Path
from backend.services.consent_factory import create_consent_service

import pytest

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL

from backend.schemas.consent import (
    ConsentPurpose,
    ConsentStatus,
    GrantConsentRequest,
    WithdrawConsentRequest,
)

from backend.services.consent_service import ConsentService
from backend.services.consent_repository import (
    SQLAlchemyConsentRepository,
)


SEED_TABLES = (
    "users",
    "orders",
    "tickets",
    "marketing_list",
)


@pytest.fixture
def seed_repository(tmp_path):
    """
    Copy the real seed database to a temporary location.

    All tests use the copy, never the original shop.db.
    """

    original_db = Path("seed_app") / "shop.db"

    assert original_db.is_file(), (
        f"Seed database not found: {original_db}"
    )

    test_db = tmp_path / "shop_test.db"
    shutil.copy2(original_db, test_db)

    database_url = URL.create(
        "sqlite",
        database=str(test_db).replace("\\", "/"),
    )

    engine = create_engine(database_url)

    # Record original seed table row counts.
    with engine.connect() as connection:
        original_counts = {
            table: connection.execute(
                text(f"SELECT COUNT(*) FROM {table}")
            ).scalar_one()
            for table in SEED_TABLES
        }

    repository = SQLAlchemyConsentRepository(engine)
    repository.create_tables()

    yield repository, engine, original_counts

    engine.dispose()


@pytest.fixture
def seed_service(seed_repository):
    repository, _, _ = seed_repository

    return ConsentService(
        repository=repository,
        purpose_fields={
            ConsentPurpose.MARKETING_SMS: ("phone",)
        },
    )


def test_consent_tables_are_added_without_removing_seed_tables(
    seed_repository,
):
    repository, engine, _ = seed_repository

    existing_tables = set(
        inspect(engine).get_table_names()
    )

    assert set(SEED_TABLES).issubset(existing_tables)

    assert "consent_records" in existing_tables
    assert "consent_audit" in existing_tables

    assert repository.user_exists("user_402") is True


def test_real_seed_user_can_grant_consent(seed_service, seed_repository):
    repository, _, _ = seed_repository

    response = seed_service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    assert response.status == ConsentStatus.GRANTED

    current = repository.get_current(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert current is not None
    assert current.status == ConsentStatus.GRANTED

    assert repository.verify_audit_chain() is True


def test_real_seed_user_can_withdraw_consent(
    seed_service,
    seed_repository,
):
    repository, _, _ = seed_repository

    seed_service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    response = seed_service.withdraw(
        WithdrawConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
        )
    )

    assert response.status == ConsentStatus.WITHDRAWN

    decision = seed_service.check_consent(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert decision.allowed is False
    assert decision.status == ConsentStatus.WITHDRAWN

    history = repository.get_audit_history("user_402")

    assert [event["action"] for event in history] == [
        "GRANTED",
        "WITHDRAWN",
    ]

    assert repository.verify_audit_chain() is True


def test_original_seed_table_counts_are_preserved(
    seed_repository,
    seed_service,
):
    repository, engine, original_counts = seed_repository

    seed_service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    # Verify that consent operations do not change
    # original users, orders, tickets or marketing rows.
    with engine.connect() as connection:
        current_counts = {
            table: connection.execute(
                text(f"SELECT COUNT(*) FROM {table}")
            ).scalar_one()
            for table in SEED_TABLES
        }

    assert current_counts == original_counts

    assert repository.get_current(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    ).status == ConsentStatus.GRANTED
def test_factory_works_with_seed_database_copy(seed_repository):
    repository, engine, original_counts = seed_repository

    # Build the service using the existing test database engine.
    service = create_consent_service(engine)

    # Initially, marketing consent must be denied.
    initial = service.check_consent(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert initial.allowed is False
    assert initial.status == ConsentStatus.NEVER_ASKED

    # Grant marketing consent.
    service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    assert service.check_consent(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    ).allowed is True

    # Withdraw marketing consent.
    service.withdraw(
        WithdrawConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
        )
    )

    assert service.check_consent(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    ).allowed is False

    # Verify audit history.
    history = repository.get_audit_history("user_402")

    assert len(history) == 2
    assert history[0]["action"] == "GRANTED"
    assert history[1]["action"] == "WITHDRAWN"
    assert repository.verify_audit_chain() is True

    # Verify original seed table counts are unchanged.
    with engine.connect() as connection:
        current_counts = {
            table: connection.execute(
                text(f"SELECT COUNT(*) FROM {table}")
            ).scalar_one()
            for table in SEED_TABLES
        }

    assert current_counts == original_counts