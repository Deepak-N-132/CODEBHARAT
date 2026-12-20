
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping, Protocol, Sequence
from uuid import uuid4

from backend.schemas.consent import (
    ConsentPurpose,
    ConsentStatus,
    ConsentOverviewResponse,
    ConsentMutationResponse,
    ConsentCheckResponse,
    PurposeConsentState,
    GrantConsentRequest,
    WithdrawConsentRequest,
)


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------
# Service errors
# ---------------------------------------------------------

class ConsentServiceError(Exception):
    """Base exception for consent service errors."""


class UnknownUserError(ConsentServiceError):
    """Raised when the requested user does not exist."""


class PurposeNotConfiguredError(ConsentServiceError):
    """Raised when a purpose has no approved field mapping."""


class InvalidConsentFieldsError(ConsentServiceError):
    """Raised when a request contains fields outside its purpose."""


# ---------------------------------------------------------
# Data objects exchanged with the repository
# ---------------------------------------------------------

@dataclass(frozen=True)
class ConsentRecord:
    user_id: str
    purpose: ConsentPurpose
    fields: tuple[str, ...]
    status: ConsentStatus
    updated_at: datetime
    actor: str
    source: str


@dataclass(frozen=True)
class ConsentAuditEvent:
    event_id: str
    user_id: str
    purpose: ConsentPurpose
    action: str
    fields: tuple[str, ...]
    previous_status: ConsentStatus
    new_status: ConsentStatus
    occurred_at: datetime
    actor: str
    source: str


# ---------------------------------------------------------
# Repository interface
# ---------------------------------------------------------

class ConsentRepository(Protocol):
    """
    Persistence interface.

    The SQLAlchemy implementation will use the team's shared
    database session and agreed consent models.
    """

    def user_exists(self, user_id: str) -> bool:
        ...

    def get_current(
        self,
        user_id: str,
        purpose: ConsentPurpose
    ) -> ConsentRecord | None:
        ...

    def save_transition(
        self,
        record: ConsentRecord,
        event: ConsentAuditEvent
    ) -> None:
        """
        Save current consent and append its audit event
        in the same database transaction.
        """
        ...


# ---------------------------------------------------------
# Main consent service
# ---------------------------------------------------------

class ConsentService:
    def __init__(
        self,
        repository: ConsentRepository,
        purpose_fields: Mapping[
            ConsentPurpose, Sequence[str]
        ],
    ):
        self.repository = repository

        self.purpose_fields = {
            purpose: frozenset(fields)
            for purpose, fields in purpose_fields.items()
        }

    def _ensure_user_exists(self, user_id: str) -> None:
        if not self.repository.user_exists(user_id):
            raise UnknownUserError(
                f"User '{user_id}' does not exist."
            )

    def _get_allowed_fields(
        self,
        purpose: ConsentPurpose
    ) -> frozenset[str]:

        allowed = self.purpose_fields.get(purpose)

        if not allowed:
            raise PurposeNotConfiguredError(
                f"No approved field mapping exists for "
                f"purpose '{purpose.value}'."
            )

        return allowed

    def _validate_fields(
        self,
        purpose: ConsentPurpose,
        requested_fields: Sequence[str]
    ) -> tuple[str, ...]:

        allowed_fields = self._get_allowed_fields(purpose)
        requested = frozenset(requested_fields)

        if not requested:
            raise InvalidConsentFieldsError(
                "At least one field must be selected."
            )

        invalid_fields = requested - allowed_fields

        if invalid_fields:
            raise InvalidConsentFieldsError(
                "Fields are not allowed for this purpose: "
                + ", ".join(sorted(invalid_fields))
            )

        return tuple(sorted(requested))

    # -----------------------------------------------------
    # Grant consent
    # -----------------------------------------------------

    def grant(
        self,
        request: GrantConsentRequest
    ) -> ConsentMutationResponse:

        self._ensure_user_exists(request.user_id)

        fields = self._validate_fields(
            request.purpose,
            request.fields
        )

        previous = self.repository.get_current(
            request.user_id,
            request.purpose
        )

        now = utc_now()

        changed = (
            previous is None
            or previous.status != ConsentStatus.GRANTED
            or previous.fields != fields
        )

        record = ConsentRecord(
            user_id=request.user_id,
            purpose=request.purpose,
            fields=fields,
            status=ConsentStatus.GRANTED,
            updated_at=now,
            actor=request.actor,
            source=request.source,
        )

        event = ConsentAuditEvent(
            event_id=str(uuid4()),
            user_id=request.user_id,
            purpose=request.purpose,
            action="GRANTED",
            fields=fields,
            previous_status=(
                previous.status
                if previous
                else ConsentStatus.NEVER_ASKED
            ),
            new_status=ConsentStatus.GRANTED,
            occurred_at=now,
            actor=request.actor,
            source=request.source,
        )

        self.repository.save_transition(record, event)

        return ConsentMutationResponse(
            user_id=request.user_id,
            purpose=request.purpose,
            fields=list(fields),
            status=ConsentStatus.GRANTED,
            changed=changed,
            occurred_at=now,
            message="Consent granted successfully.",
        )

    # -----------------------------------------------------
    # Withdraw consent
    # -----------------------------------------------------

    def withdraw(
        self,
        request: WithdrawConsentRequest
    ) -> ConsentMutationResponse:

        self._ensure_user_exists(request.user_id)

        allowed_fields = self._get_allowed_fields(
            request.purpose
        )

        previous = self.repository.get_current(
            request.user_id,
            request.purpose
        )

        if previous:
            fields = previous.fields
        else:
            fields = tuple(sorted(allowed_fields))

        now = utc_now()

        changed = (
            previous is None
            or previous.status != ConsentStatus.WITHDRAWN
        )

        record = ConsentRecord(
            user_id=request.user_id,
            purpose=request.purpose,
            fields=fields,
            status=ConsentStatus.WITHDRAWN,
            updated_at=now,
            actor=request.actor,
            source=request.source,
        )

        event = ConsentAuditEvent(
            event_id=str(uuid4()),
            user_id=request.user_id,
            purpose=request.purpose,
            action="WITHDRAWN",
            fields=fields,
            previous_status=(
                previous.status
                if previous
                else ConsentStatus.NEVER_ASKED
            ),
            new_status=ConsentStatus.WITHDRAWN,
            occurred_at=now,
            actor=request.actor,
            source=request.source,
        )

        self.repository.save_transition(record, event)

        return ConsentMutationResponse(
            user_id=request.user_id,
            purpose=request.purpose,
            fields=list(fields),
            status=ConsentStatus.WITHDRAWN,
            changed=changed,
            occurred_at=now,
            message="Consent withdrawn successfully.",
        )

    # -----------------------------------------------------
    # Retrieve all purpose-specific consent states
    # -----------------------------------------------------

    def get_overview(
        self,
        user_id: str
    ) -> ConsentOverviewResponse:

        self._ensure_user_exists(user_id)

        purposes = []

        for purpose in ConsentPurpose:

            current = self.repository.get_current(
                user_id,
                purpose
            )

            configured_fields = self.purpose_fields.get(
                purpose,
                frozenset()
            )

            purposes.append(
                PurposeConsentState(
                    purpose=purpose,
                    fields=(
                        list(current.fields)
                        if current
                        else sorted(configured_fields)
                    ),
                    status=(
                        current.status
                        if current
                        else ConsentStatus.NEVER_ASKED
                    ),
                    updated_at=(
                        current.updated_at
                        if current
                        else None
                    ),
                    actor=(
                        current.actor
                        if current
                        else None
                    ),
                )
            )

        return ConsentOverviewResponse(
            user_id=user_id,
            purposes=purposes,
        )

    # -----------------------------------------------------
    # Check consent before a protected operation
    # -----------------------------------------------------

    def check_consent(
        self,
        user_id: str,
        purpose: ConsentPurpose
    ) -> ConsentCheckResponse:

        self._ensure_user_exists(user_id)

        current = self.repository.get_current(
            user_id,
            purpose
        )

        status = (
            current.status
            if current
            else ConsentStatus.NEVER_ASKED
        )

        allowed = status == ConsentStatus.GRANTED

        if allowed:
            reason_code = "CONSENT_GRANTED"
        elif status == ConsentStatus.WITHDRAWN:
            reason_code = "CONSENT_WITHDRAWN"
        else:
            reason_code = "NO_CONSENT_RECORD"

        return ConsentCheckResponse(
            user_id=user_id,
            purpose=purpose,
            allowed=allowed,
            status=status,
            reason_code=reason_code,
            checked_at=utc_now(),
        )
