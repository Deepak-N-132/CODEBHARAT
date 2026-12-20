
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.schemas.consent import (
    GrantConsentRequest,
    WithdrawConsentRequest,
    ConsentCheckRequest,
    ConsentOverviewResponse,
    ConsentMutationResponse,
    ConsentCheckResponse,
)

from backend.services.consent_service import (
    ConsentService,
    UnknownUserError,
    InvalidConsentFieldsError,
    PurposeNotConfiguredError,
)


router = APIRouter(
    prefix="/api/consent",
    tags=["Consent Management"],
)


# ---------------------------------------------------------
# Service dependency
# ---------------------------------------------------------

def get_consent_service(request: Request) -> ConsentService | None:
    """
    Get the configured consent service from the FastAPI app.

    Member 4 will connect the shared SQLAlchemy-backed
    service through app.state.consent_service.
    """

    return getattr(
        request.app.state,
        "consent_service",
        None,
    )


# ---------------------------------------------------------
# Consistent API error response
# ---------------------------------------------------------

def api_error(
    status_code: int,
    detail: str,
    code: str,
) -> JSONResponse:

    return JSONResponse(
        status_code=status_code,
        content={
            "detail": detail,
            "code": code,
        },
    )


def service_unavailable():
    return api_error(
        503,
        "Consent service is not configured yet.",
        "CONSENT_SERVICE_UNAVAILABLE",
    )


# ---------------------------------------------------------
# 1. Retrieve all consent states for a user
# GET /api/consent/{user_id}
# ---------------------------------------------------------

@router.get(
    "/{user_id}",
    response_model=ConsentOverviewResponse,
)
def get_user_consent(
    user_id: str,
    service: ConsentService | None = Depends(
        get_consent_service
    ),
):

    if service is None:
        return service_unavailable()

    try:
        return service.get_overview(user_id)

    except UnknownUserError:
        return api_error(
            404,
            "User not found.",
            "USER_NOT_FOUND",
        )


# ---------------------------------------------------------
# 2. Grant one purpose
# POST /api/consent/grant
# ---------------------------------------------------------

@router.post(
    "/grant",
    response_model=ConsentMutationResponse,
)
def grant_consent(
    request: GrantConsentRequest,
    service: ConsentService | None = Depends(
        get_consent_service
    ),
):

    if service is None:
        return service_unavailable()

    try:
        return service.grant(request)

    except UnknownUserError:
        return api_error(
            404,
            "User not found.",
            "USER_NOT_FOUND",
        )

    except InvalidConsentFieldsError as exc:
        return api_error(
            400,
            str(exc),
            "INVALID_CONSENT_FIELDS",
        )

    except PurposeNotConfiguredError as exc:
        return api_error(
            503,
            str(exc),
            "PURPOSE_NOT_CONFIGURED",
        )


# ---------------------------------------------------------
# 3. Withdraw one purpose
# POST /api/consent/withdraw
# ---------------------------------------------------------

@router.post(
    "/withdraw",
    response_model=ConsentMutationResponse,
)
def withdraw_consent(
    request: WithdrawConsentRequest,
    service: ConsentService | None = Depends(
        get_consent_service
    ),
):

    if service is None:
        return service_unavailable()

    try:
        return service.withdraw(request)

    except UnknownUserError:
        return api_error(
            404,
            "User not found.",
            "USER_NOT_FOUND",
        )

    except PurposeNotConfiguredError as exc:
        return api_error(
            503,
            str(exc),
            "PURPOSE_NOT_CONFIGURED",
        )


# ---------------------------------------------------------
# 4. Check consent before processing
# POST /api/consent/check
# ---------------------------------------------------------

@router.post(
    "/check",
    response_model=ConsentCheckResponse,
)
def check_consent(
    request: ConsentCheckRequest,
    service: ConsentService | None = Depends(
        get_consent_service
    ),
):

    if service is None:
        return service_unavailable()

    try:
        return service.check_consent(
            user_id=request.user_id,
            purpose=request.purpose,
        )

    except UnknownUserError:
        return api_error(
            404,
            "User not found.",
            "USER_NOT_FOUND",
        )
