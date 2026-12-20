
import pytest

from sqlalchemy import (
    Column,
    MetaData,
    String,
    Table,
    create_engine,
    insert,
    text,
)
from sqlalchemy.pool import StaticPool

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


@pytest.fixture
def repository():
    """
    Create a disposable in-memory SQLite database.

    This fixture never opens or modifies the real shop.db.
    """

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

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

    repo = SQLAlchemyConsentRepository(engine)
    repo.create_tables()

    yield repo

    engine.dispose()


@pytest.fixture
def service(repository):
    return ConsentService(
        repository=repository,
        purpose_fields={
            ConsentPurpose.MARKETING_SMS: ("phone",)
        },
    )


def test_repository_checks_existing_user(repository):
    assert repository.user_exists("user_402") is True
    assert repository.user_exists("unknown_user") is False


def test_repository_persists_granted_consent(
    repository,
    service,
):
    request = GrantConsentRequest(
        user_id="user_402",
        purpose=ConsentPurpose.MARKETING_SMS,
        fields=["phone"],
    )

    response = service.grant(request)

    assert response.status == ConsentStatus.GRANTED

    saved = repository.get_current(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert saved is not None
    assert saved.status == ConsentStatus.GRANTED
    assert saved.fields == ("phone",)

    history = repository.get_audit_history("user_402")

    assert len(history) == 1
    assert history[0]["action"] == "GRANTED"
    assert repository.verify_audit_chain() is True


def test_repository_preserves_grant_and_withdrawal_history(
    repository,
    service,
):
    service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    service.withdraw(
        WithdrawConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
        )
    )

    current = repository.get_current(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert current.status == ConsentStatus.WITHDRAWN

    history = repository.get_audit_history("user_402")

    assert len(history) == 2
    assert history[0]["action"] == "GRANTED"
    assert history[1]["action"] == "WITHDRAWN"

    assert repository.verify_audit_chain() is True


def test_repository_detects_audit_tampering(
    repository,
    service,
):
    service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    assert repository.verify_audit_chain() is True

    # Simulate an unauthorized change to an audit event.
    with repository.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE consent_audit "
                "SET action = 'ALTERED' WHERE id = 1"
            )
        )

    assert repository.verify_audit_chain() is False
