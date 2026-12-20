
import pytest

from sqlalchemy import (
    Column,
    MetaData,
    String,
    Table,
    create_engine,
    inspect,
    insert,
)

from backend.schemas.consent import (
    ConsentPurpose,
    ConsentStatus,
    GrantConsentRequest,
    WithdrawConsentRequest,
)

from backend.services.consent_factory import (
    create_consent_service,
)

from backend.services.consent_repository import (
    SQLAlchemyConsentRepository,
)

from backend.services.consent_service import (
    PurposeNotConfiguredError,
)


@pytest.fixture
def test_engine():
    """
    Create a temporary SQLite database for factory tests.

    This database is separate from the original seed_app/shop.db.
    """

    engine = create_engine("sqlite://")

    metadata = MetaData()

    users = Table(
        "users",
        metadata,
        Column("id", String(64), primary_key=True),
    )

    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            insert(users).values(id="user_402")
        )

    yield engine

    engine.dispose()


def test_factory_does_not_create_tables_by_default(test_engine):
    service = create_consent_service(test_engine)

    assert service is not None

    tables = set(inspect(test_engine).get_table_names())

    assert "users" in tables
    assert "consent_records" not in tables
    assert "consent_audit" not in tables


def test_factory_creates_only_consent_tables_when_enabled(test_engine):
    service = create_consent_service(
        test_engine,
        initialize_schema=True,
    )

    assert service is not None

    tables = set(inspect(test_engine).get_table_names())

    assert "users" in tables
    assert "consent_records" in tables
    assert "consent_audit" in tables

    # Original seed tables must not be deleted or replaced.
    assert "orders" not in tables
    assert "tickets" not in tables
    assert "marketing_list" not in tables


def test_factory_persists_grant_and_withdrawal(test_engine):
    service = create_consent_service(
        test_engine,
        initialize_schema=True,
    )

    grant_response = service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    assert grant_response.status == ConsentStatus.GRANTED

    granted_decision = service.check_consent(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert granted_decision.allowed is True

    withdraw_response = service.withdraw(
        WithdrawConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
        )
    )

    assert withdraw_response.status == ConsentStatus.WITHDRAWN

    withdrawn_decision = service.check_consent(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert withdrawn_decision.allowed is False

    # Verify that both events remain in persistent audit history.
    repository = SQLAlchemyConsentRepository(test_engine)

    history = repository.get_audit_history("user_402")

    assert len(history) == 2
    assert history[0]["action"] == "GRANTED"
    assert history[1]["action"] == "WITHDRAWN"

    assert repository.verify_audit_chain() is True


def test_factory_rejects_unconfigured_purpose(test_engine):
    service = create_consent_service(
        test_engine,
        initialize_schema=True,
    )

    request = GrantConsentRequest(
        user_id="user_402",
        purpose=ConsentPurpose.ANALYTICS,
        fields=["phone"],
    )

    with pytest.raises(PurposeNotConfiguredError):
        service.grant(request)
