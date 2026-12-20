
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.schemas.consent import ConsentPurpose
from backend.services.consent_service import (
    ConsentService,
    UnknownUserError,
)
from backend.services.marketing_gateway import (
    SeedMarketingForwarder,
    SeedAppUnavailableError,
)


router = APIRouter(
    prefix="/api/marketing",
    tags=["Protected Marketing"],
)


def get_consent_service(
    request: Request,
) -> ConsentService | None:
    return getattr(
        request.app.state,
        "consent_service",
        None,
    )


def get_marketing_forwarder(
    request: Request,
) -> SeedMarketingForwarder | None:
    return getattr(
        request.app.state,
        "marketing_forwarder",
        None,
    )


@router.post("/send/{user_id}")
def send_marketing(
    user_id: str,
    service: ConsentService | None = Depends(
        get_consent_service
    ),
    forwarder: SeedMarketingForwarder | None = Depends(
        get_marketing_forwarder
    ),
):
    """
    Protect the original seed application's marketing action.

    Consent is checked before the seed application is contacted.
    """

    if service is None:
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Consent service is not configured.",
                "code": "CONSENT_SERVICE_UNAVAILABLE",
            },
        )

    if forwarder is None:
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Marketing gateway is not configured.",
                "code": "MARKETING_GATEWAY_UNAVAILABLE",
            },
        )

    # Step 1: Check the latest consent state from the repository.
    try:
        decision = service.check_consent(
            user_id=user_id,
            purpose=ConsentPurpose.MARKETING_SMS,
        )

    except UnknownUserError:
        return JSONResponse(
            status_code=404,
            content={
                "detail": "User not found.",
                "code": "USER_NOT_FOUND",
            },
        )

    # Step 2: Deny processing before contacting the seed app.
    if not decision.allowed:
        return JSONResponse(
            status_code=403,
            content={
                "detail": (
                    "Marketing is not allowed because "
                    "valid consent is unavailable."
                ),
                "code": decision.reason_code,
                "purpose": decision.purpose.value,
                "status": decision.status.value,
            },
        )

    # Step 3: Forward only after consent is granted.
    try:
        status_code, response_body = forwarder.send(user_id)

    except SeedAppUnavailableError:
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Seed application is unavailable.",
                "code": "SEED_APP_UNAVAILABLE",
            },
        )

    return JSONResponse(
        status_code=status_code,
        content=response_body,
    )
