"""HTTP endpoints for preview-first erasure requests."""

from fastapi import APIRouter, Header, HTTPException, Response, status

from backend.schemas.erasure import (
    ErasureAuthorization,
    ErasureCreateRequest,
    ErasureRequestResponse,
)
from backend.services.erasure_service import (
    RequestConflictError,
    RequestNotFoundError,
    authorize_and_execute,
    create_erasure_request,
    get_erasure_certificate,
    get_erasure_request,
    preview_erasure_request,
    verify_erasure_request,
)


router = APIRouter(prefix="/erasure", tags=["Data Erasure"])


def _create_request(request: ErasureCreateRequest, idempotency_key: str | None):
    try:
        result = create_erasure_request(
            identity=request.identity(),
            requested_by=request.requested_by,
            reason=request.reason,
            idempotency_key=idempotency_key or request.idempotency_key,
        )
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    if result["status"] == "NOT_FOUND":
        raise HTTPException(status_code=404, detail="No matching user was found.")
    if result["status"] == "AMBIGUOUS":
        raise HTTPException(
            status_code=409,
            detail="Identity is ambiguous; no request was created.",
        )
    return result


@router.post("/requests", response_model=ErasureRequestResponse, status_code=201)
def create_request(
    request: ErasureCreateRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    """Create a tracked request; this endpoint never changes user data."""
    result = _create_request(request, idempotency_key)
    if request.idempotency_key or idempotency_key:
        response.status_code = status.HTTP_200_OK
    return result


@router.post("/request", response_model=ErasureRequestResponse, status_code=201)
def create_legacy_request(
    request: ErasureCreateRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    """Compatibility path; legacy requests no longer execute deletion inline."""
    return create_request(request, response, idempotency_key)


@router.post("/requests/{request_id}/preview")
def preview_request(request_id: str):
    """Return locations and retention decisions without modifying source data."""
    try:
        return preview_erasure_request(request_id)
    except RequestNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RequestConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post(
    "/requests/{request_id}/authorize-execute",
    response_model=ErasureRequestResponse,
)
def authorize_request(request_id: str, authorization: ErasureAuthorization):
    """Record explicit authorization; policy gates may still block execution."""
    try:
        return authorize_and_execute(
            request_id=request_id,
            authorized_by=authorization.authorized_by,
            confirm_request_id=authorization.confirm_request_id,
        )
    except RequestNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RequestConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get(
    "/requests/{request_id}",
    response_model=ErasureRequestResponse,
)
def request_status(request_id: str):
    """Return the current workflow state without identity PII."""
    try:
        return get_erasure_request(request_id)
    except RequestNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/requests/{request_id}/verify")
def verify_request(request_id: str):
    """Verify an execution; unavailable until an approved executor completes."""
    try:
        return verify_erasure_request(request_id)
    except RequestNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RequestConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/requests/{request_id}/certificate")
def erasure_certificate(request_id: str):
    """Return a certificate only when backed by stored verification evidence."""
    try:
        return get_erasure_certificate(request_id)
    except RequestNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except RequestConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
