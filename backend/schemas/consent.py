
from datetime import datetime, timezone
from enum import Enum
from typing import Annotated
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class ConsentPurpose(str, Enum):
    """Separate purposes supported by the initial project blueprint."""

    MARKETING_SMS = "marketing_sms"
    ORDER_SERVICE = "order_service"
    SUPPORT_RESPONSE = "support_response"
    ANALYTICS = "analytics"


class ConsentStatus(str, Enum):
    """Possible consent states."""

    GRANTED = "GRANTED"
    WITHDRAWN = "WITHDRAWN"
    NEVER_ASKED = "NEVER_ASKED"


ConsentField = Annotated[
    str,
    Field(min_length=1, max_length=100)
]

UserId = Annotated[
    str,
    Field(min_length=1, max_length=64)
]


class ConsentBaseSchema(BaseModel):
    """Common validation rules for consent API schemas."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )


class GrantConsentRequest(ConsentBaseSchema):
    """Request body for granting one specific purpose."""

    user_id: UserId
    purpose: ConsentPurpose
    fields: list[ConsentField] = Field(min_length=1, max_length=30)
    actor: str = Field(default="user", min_length=1, max_length=100)
    source: str = Field(
        default="self_service_portal",
        min_length=1,
        max_length=100
    )

    @field_validator("fields")
    @classmethod
    def validate_unique_fields(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Duplicate fields are not allowed.")
        return values


class WithdrawConsentRequest(ConsentBaseSchema):
    """Request body for withdrawing one specific purpose."""

    user_id: UserId
    purpose: ConsentPurpose
    actor: str = Field(default="user", min_length=1, max_length=100)
    source: str = Field(
        default="self_service_portal",
        min_length=1,
        max_length=100
    )


class ConsentCheckRequest(ConsentBaseSchema):
    """Request body for checking permission before processing."""

    user_id: UserId
    purpose: ConsentPurpose


class PurposeConsentState(ConsentBaseSchema):
    """Current consent state for one purpose."""

    purpose: ConsentPurpose
    fields: list[str]
    status: ConsentStatus
    updated_at: datetime | None = None
    actor: str | None = None


class ConsentOverviewResponse(ConsentBaseSchema):
    """Response containing all purpose-specific consent states."""

    user_id: UserId
    purposes: list[PurposeConsentState]


class ConsentMutationResponse(ConsentBaseSchema):
    """Response after a grant or withdrawal operation."""

    operation_id: str = Field(
        default_factory=lambda: str(uuid4())
    )
    user_id: UserId
    purpose: ConsentPurpose
    fields: list[str]
    status: ConsentStatus
    changed: bool
    occurred_at: datetime = Field(default_factory=utc_now)
    message: str


class ConsentCheckResponse(ConsentBaseSchema):
    """Result of a backend consent decision."""

    user_id: UserId
    purpose: ConsentPurpose
    allowed: bool
    status: ConsentStatus
    reason_code: str
    checked_at: datetime = Field(default_factory=utc_now)
