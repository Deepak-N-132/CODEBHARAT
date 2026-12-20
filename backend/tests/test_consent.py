
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.schemas.consent import (
    ConsentPurpose,
    ConsentStatus,
    GrantConsentRequest,
    WithdrawConsentRequest,
)

from backend.services.consent_service import (
    ConsentService,
    ConsentRecord,
    ConsentAuditEvent,
    UnknownUserError,
    InvalidConsentFieldsError,
)

from backend.routes.consent import router as consent_router
from backend.routes.marketing import router as marketing_router


# =========================================================
# IN-MEMORY REPOSITORY FOR TESTING
# =========================================================

class InMemoryConsentRepository:
    """
    Temporary repository used only for tests.

    It does not connect to or modify the real shop.db.
    """

    def __init__(self):
        self.users = {"user_402"}
        self.records = {}
        self.events = []

    def user_exists(self, user_id: str) -> bool:
        return user_id in self.users

    def get_current(
        self,
        user_id: str,
        purpose: ConsentPurpose
    ):
        return self.records.get((user_id, purpose))

    def save_transition(
        self,
        record: ConsentRecord,
        event: ConsentAuditEvent
    ) -> None:
        self.records[(record.user_id, record.purpose)] = record
        self.events.append(event)


# =========================================================
# PYTEST FIXTURES
# =========================================================

@pytest.fixture
def repository():
    return InMemoryConsentRepository()


@pytest.fixture
def service(repository):
    # Test-only field mapping.
    # Final purpose mappings must be approved by the team.
    purpose_fields = {
        ConsentPurpose.MARKETING_SMS: ("phone",)
    }

    return ConsentService(
        repository=repository,
        purpose_fields=purpose_fields,
    )


# =========================================================
# CONSENT SERVICE TESTS
# =========================================================

def test_grant_consent(service, repository):
    request = GrantConsentRequest(
        user_id="user_402",
        purpose=ConsentPurpose.MARKETING_SMS,
        fields=["phone"],
    )

    response = service.grant(request)

    assert response.status == ConsentStatus.GRANTED
    assert response.changed is True
    assert response.fields == ["phone"]

    saved = repository.get_current(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert saved is not None
    assert saved.status == ConsentStatus.GRANTED
    assert len(repository.events) == 1
    assert repository.events[0].action == "GRANTED"


def test_missing_consent_is_denied(service):
    result = service.check_consent(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert result.allowed is False
    assert result.status == ConsentStatus.NEVER_ASKED
    assert result.reason_code == "NO_CONSENT_RECORD"


def test_withdrawal_blocks_processing(service, repository):
    grant_request = GrantConsentRequest(
        user_id="user_402",
        purpose=ConsentPurpose.MARKETING_SMS,
        fields=["phone"],
    )

    service.grant(grant_request)

    withdraw_request = WithdrawConsentRequest(
        user_id="user_402",
        purpose=ConsentPurpose.MARKETING_SMS,
    )

    response = service.withdraw(withdraw_request)

    assert response.status == ConsentStatus.WITHDRAWN
    assert response.changed is True

    result = service.check_consent(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert result.allowed is False
    assert result.status == ConsentStatus.WITHDRAWN
    assert result.reason_code == "CONSENT_WITHDRAWN"

    assert len(repository.events) == 2
    assert repository.events[0].action == "GRANTED"
    assert repository.events[1].action == "WITHDRAWN"


def test_purposes_are_independent(service):
    service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    analytics_result = service.check_consent(
        "user_402",
        ConsentPurpose.ANALYTICS,
    )

    assert analytics_result.allowed is False
    assert analytics_result.status == ConsentStatus.NEVER_ASKED


def test_invalid_field_is_rejected(service):
    request = GrantConsentRequest(
        user_id="user_402",
        purpose=ConsentPurpose.MARKETING_SMS,
        fields=["email"],
    )

    with pytest.raises(InvalidConsentFieldsError):
        service.grant(request)


def test_unknown_user_is_rejected(service):
    request = GrantConsentRequest(
        user_id="unknown_user",
        purpose=ConsentPurpose.MARKETING_SMS,
        fields=["phone"],
    )

    with pytest.raises(UnknownUserError):
        service.grant(request)


def test_repeated_withdrawal_is_safe(service, repository):
    request = WithdrawConsentRequest(
        user_id="user_402",
        purpose=ConsentPurpose.MARKETING_SMS,
    )

    first_response = service.withdraw(request)
    second_response = service.withdraw(request)

    assert first_response.changed is True
    assert second_response.changed is False

    current = repository.get_current(
        "user_402",
        ConsentPurpose.MARKETING_SMS,
    )

    assert current.status == ConsentStatus.WITHDRAWN


def test_overview_returns_all_purpose_states(service):
    service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    overview = service.get_overview("user_402")

    assert overview.user_id == "user_402"
    assert len(overview.purposes) == len(ConsentPurpose)

    marketing_state = next(
        item
        for item in overview.purposes
        if item.purpose == ConsentPurpose.MARKETING_SMS
    )

    assert marketing_state.status == ConsentStatus.GRANTED


# =========================================================
# FASTAPI CONSENT ROUTE TESTS
# =========================================================

def create_test_client(service):
    app = FastAPI()
    app.state.consent_service = service
    app.include_router(consent_router)

    return TestClient(app)


def test_api_get_consent_overview(service):
    client = create_test_client(service)

    response = client.get("/api/consent/user_402")

    assert response.status_code == 200

    data = response.json()

    assert data["user_id"] == "user_402"
    assert len(data["purposes"]) == len(ConsentPurpose)


def test_api_grant_and_check_consent(service):
    client = create_test_client(service)

    grant_response = client.post(
        "/api/consent/grant",
        json={
            "user_id": "user_402",
            "purpose": "marketing_sms",
            "fields": ["phone"],
        },
    )

    assert grant_response.status_code == 200
    assert grant_response.json()["status"] == "GRANTED"

    check_response = client.post(
        "/api/consent/check",
        json={
            "user_id": "user_402",
            "purpose": "marketing_sms",
        },
    )

    assert check_response.status_code == 200
    assert check_response.json()["allowed"] is True


def test_api_withdraw_and_check_consent(service):
    client = create_test_client(service)

    client.post(
        "/api/consent/grant",
        json={
            "user_id": "user_402",
            "purpose": "marketing_sms",
            "fields": ["phone"],
        },
    )

    withdraw_response = client.post(
        "/api/consent/withdraw",
        json={
            "user_id": "user_402",
            "purpose": "marketing_sms",
        },
    )

    assert withdraw_response.status_code == 200
    assert withdraw_response.json()["status"] == "WITHDRAWN"

    check_response = client.post(
        "/api/consent/check",
        json={
            "user_id": "user_402",
            "purpose": "marketing_sms",
        },
    )

    assert check_response.status_code == 200
    assert check_response.json()["allowed"] is False


def test_api_unknown_user_returns_404(service):
    client = create_test_client(service)

    response = client.get(
        "/api/consent/unknown_user"
    )

    assert response.status_code == 404
    assert response.json()["code"] == "USER_NOT_FOUND"


def test_api_unconfigured_service_returns_503():
    app = FastAPI()
    app.include_router(consent_router)

    client = TestClient(app)

    response = client.get(
        "/api/consent/user_402"
    )

    assert response.status_code == 503
    assert response.json()["code"] == "CONSENT_SERVICE_UNAVAILABLE"


# =========================================================
# PROTECTED MARKETING ROUTE TESTS
# =========================================================

class FakeMarketingForwarder:
    """
    Fake forwarder used for testing.

    It records calls but never sends actual marketing messages.
    """

    def __init__(self):
        self.calls = []

    def send(self, user_id: str):
        self.calls.append(user_id)

        return 200, {
            "status": "forwarded",
            "message": "Test marketing operation completed.",
        }


def create_marketing_client(service, forwarder):
    app = FastAPI()

    app.state.consent_service = service
    app.state.marketing_forwarder = forwarder

    app.include_router(marketing_router)

    return TestClient(app)


def test_marketing_without_consent_is_blocked(service):
    forwarder = FakeMarketingForwarder()
    client = create_marketing_client(service, forwarder)

    response = client.post(
        "/api/marketing/send/user_402"
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NO_CONSENT_RECORD"

    # The original seed application must not be contacted.
    assert forwarder.calls == []


def test_marketing_after_withdrawal_is_blocked(service):
    forwarder = FakeMarketingForwarder()
    client = create_marketing_client(service, forwarder)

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

    response = client.post(
        "/api/marketing/send/user_402"
    )

    assert response.status_code == 403
    assert response.json()["code"] == "CONSENT_WITHDRAWN"

    # Withdrawal must prevent forwarding.
    assert forwarder.calls == []


def test_marketing_with_granted_consent_is_allowed(service):
    forwarder = FakeMarketingForwarder()
    client = create_marketing_client(service, forwarder)

    service.grant(
        GrantConsentRequest(
            user_id="user_402",
            purpose=ConsentPurpose.MARKETING_SMS,
            fields=["phone"],
        )
    )

    response = client.post(
        "/api/marketing/send/user_402"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "forwarded"

    # Forwarding happens exactly once after consent is granted.
    assert forwarder.calls == ["user_402"]
