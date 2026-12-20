"""API schemas for the data-erasure request workflow."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


_ACTOR_PATTERN = r"^[A-Za-z0-9._-]+$"


class ErasureCreateRequest(BaseModel):
    """Create an erasure request using one or more exact identity fields."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    user_id: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    phone: str | None = Field(default=None, min_length=7, max_length=32)
    requested_by: str = Field(
        default="legacy-client",
        min_length=1,
        max_length=80,
        pattern=_ACTOR_PATTERN,
        description="Operator handle, not an email address or other personal data.",
    )
    reason: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def require_identity(self) -> "ErasureCreateRequest":
        if not any((self.user_id, self.email, self.phone)):
            raise ValueError("Provide user_id, email, or phone.")
        return self

    def identity(self) -> dict[str, str]:
        return {
            key: value
            for key, value in {
                "user_id": self.user_id,
                "email": self.email,
                "phone": self.phone,
            }.items()
            if value is not None
        }


class ErasureAuthorization(BaseModel):
    """Explicit second-step confirmation of a previewed request."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    authorized_by: str = Field(
        min_length=1, max_length=80, pattern=_ACTOR_PATTERN
    )
    confirm_request_id: str = Field(min_length=1, max_length=64)


class ErasureRequestResponse(BaseModel):
    """Public request state; identity values are not included."""

    request_id: str
    user_id: str | None = None
    status: str
    requested_at: str | None = None
    requested_by: str | None = None
    reason: str | None = None
    match_type: str | None = None
    preview: dict[str, Any] | None = None
    authorization: dict[str, Any] | None = None
    execution_started_at: str | None = None
    completed_at: str | None = None
    per_location_results: list[dict[str, Any]] | None = None
    verification: dict[str, Any] | None = None
