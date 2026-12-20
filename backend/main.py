"""Unified FastAPI Privacy Governance Gateway for CodeBharat — The Consent Paradox."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.config import (
    ALLOWED_CORS_ORIGINS,
    DATA_ROOT,
    DB_PATH,
    DEMO_MODE,
    MAX_REQUEST_BODY_BYTES,
    RATE_LIMIT_PER_MINUTE,
    SEED_APP_BASE_URL,
)
from backend.routes.consent import router as consent_router
from backend.routes.erasure import router as erasure_router
from backend.routes.marketing import router as marketing_router
from backend.schemas.consent import (
    ConsentPurpose,
    GrantConsentRequest,
    WithdrawConsentRequest,
)
from backend.services.audit_service import AuditService
from backend.services.auth_service import (
    DEMO_ACCOUNTS_PUBLIC,
    AuthenticatedUser,
    authenticate_user,
    count_registered_accounts,
    create_access_token,
    ensure_subject_access,
    get_current_user,
    get_optional_user,
    register_account,
    require_roles,
)
from backend.services.consent_factory import create_consent_service
from backend.services.consent_service import (
    InvalidConsentFieldsError,
    PurposeNotConfiguredError,
    UnknownUserError,
)
from backend.services.cyber_intelligence import CyberIntelligenceService
from backend.services.erasure_executor import (
    build_signed_certificate,
    execute_approved_erasure,
    list_all_erasure_requests,
)
from backend.services.erasure_service import (
    RequestConflictError,
    RequestNotFoundError,
    create_erasure_request,
    get_erasure_request,
    preview_erasure_request,
)
from backend.services.marketing_gateway import SeedMarketingForwarder
from backend.services.pii_discovery_service import (
    build_lineage_graph,
    discover_data_inventory,
)
from backend.services.policy_engine import ACTION_POLICY_RULES, PolicyEngine
from backend.services.sqlite_consent_repository import (
    DEFAULT_PURPOSE_FIELDS,
    PURPOSE_DESCRIPTIONS,
    SQLiteConsentRepository,
)

logger = logging.getLogger("consent_paradox")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# ---------------------------------------------------------
# Initialize shared governance services
# ---------------------------------------------------------

audit_service = AuditService()
consent_repo = SQLiteConsentRepository(db_path=DB_PATH, audit_service=audit_service)
consent_service = create_consent_service(db_path=DB_PATH, audit_service=audit_service)
# Reuse the exact same repository object for enriched reads
consent_service.repository = consent_repo
policy_engine = PolicyEngine(consent_repo=consent_repo, audit_service=audit_service)
cyber_service = CyberIntelligenceService(audit_service=audit_service)
marketing_forwarder = SeedMarketingForwarder(base_url=SEED_APP_BASE_URL)


def _seed_initial_state() -> None:
    """Populate initial access-log sync and bootstrap audit event if empty."""
    try:
        cyber_service.sync_access_logs()
    except Exception as exc:
        logger.warning("Initial access log sync skipped: %s", exc)

    if audit_service.count_events() == 0:
        audit_service.record_event(
            event_type="SYSTEM_BOOT",
            actor_id="system",
            resource="gateway:main",
            action="INITIALIZE",
            outcome="SUCCESS",
            metadata={"data_root": DATA_ROOT.name, "demo_mode": DEMO_MODE},
        )
        # Seed initial demo consent state for synthetic judging user user_402 if absent
        if consent_repo.user_exists("user_402"):
            for p, should_grant in (
                (ConsentPurpose.ORDER_SERVICE, True),
                (ConsentPurpose.SUPPORT_RESPONSE, True),
                (ConsentPurpose.MARKETING_SMS, False),
                (ConsentPurpose.ANALYTICS, False),
            ):
                if consent_repo.get_current("user_402", p) is None:
                    allowed = list(DEFAULT_PURPOSE_FIELDS[p])
                    if should_grant:
                        consent_service.grant(
                            GrantConsentRequest(
                                user_id="user_402",
                                purpose=p,
                                fields=allowed,
                                actor="seed_bootstrap",
                                source="initial_seed",
                            )
                        )
                    else:
                        consent_service.withdraw(
                            WithdrawConsentRequest(
                                user_id="user_402",
                                purpose=p,
                                actor="seed_bootstrap",
                                source="initial_seed",
                            )
                        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.audit_service = audit_service
    app.state.consent_repo = consent_repo
    app.state.consent_service = consent_service
    app.state.policy_engine = policy_engine
    app.state.cyber_service = cyber_service
    app.state.marketing_forwarder = marketing_forwarder
    _seed_initial_state()
    logger.info("Consent Paradox Governance Gateway started (data_root=%s)", DATA_ROOT)
    yield
    logger.info("Consent Paradox Governance Gateway shutting down")


app = FastAPI(
    title="The Consent Paradox — Privacy Governance API",
    version="2.0.0",
    description="Unified Consent Intelligence, Data Erasure & Lineage, Cybersecurity Intelligence (Isolation Forest + Risk Scoring + Correlation), and Tamper-Evident Audit API.",
    lifespan=lifespan,
)

# Restrictive CORS configured via env/config
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

# Simple in-memory per-IP sliding-window rate limiter & body-size guard + security headers
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    # Body size limit
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_REQUEST_BODY_BYTES:
        return JSONResponse(status_code=413, content={"detail": "Request payload too large."})

    # Per-IP rate limiting (skip health checks)
    if request.url.path != "/api/health":
        ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        bucket = _rate_buckets[ip]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT_PER_MINUTE:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Try again shortly."})
        bucket.append(now)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


# Mount existing member routers (backwards compatible)
app.include_router(consent_router)
app.include_router(erasure_router)
app.include_router(marketing_router)


# ---------------------------------------------------------
# Request schemas for unified endpoints
# ---------------------------------------------------------

class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=2, max_length=80)
    role: str = Field(default="customer", max_length=24)
    subject_id: str | None = Field(default=None, max_length=64)


class PolicyEvaluateRequest(BaseModel):
    subject_id: str = Field(min_length=1, max_length=64)
    purpose: str = Field(min_length=1, max_length=64)
    data_category: str = Field(min_length=1, max_length=64)
    action: str = Field(min_length=1, max_length=64)
    actor_role: str | None = None


class UnifiedGrantRequest(BaseModel):
    user_id: str | None = None
    purpose: ConsentPurpose
    fields: list[str] | None = None
    source: str = "command_center"


class IncidentIngestRequest(BaseModel):
    actor_id: str = Field(min_length=1, max_length=64)
    method: str = Field(default="GET", max_length=12)
    endpoint: str = Field(min_length=1, max_length=300)
    rows_accessed: int = Field(ge=0, le=1_000_000)
    session_id: str | None = None
    occurred_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class IncidentStatusRequest(BaseModel):
    status: str = Field(min_length=1, max_length=32)
    note: str = Field(default="", max_length=500)
    contain_actor: bool = False


class SimulateExportRequest(BaseModel):
    actor_id: str = Field(default="staff_9", max_length=64)
    table: str = Field(default="users")
    row_limit: int = Field(default=500, ge=10, le=500)


class ErasureCreateBody(BaseModel):
    user_id: str | None = None
    email: str | None = None
    phone: str | None = None
    reason: str | None = Field(default="User privacy erasure request", max_length=500)


# ---------------------------------------------------------
# Health & Auth endpoints
# ---------------------------------------------------------

@app.get("/api/health", tags=["System"])
def health():
    return {
        "status": "ok",
        "service": "The Consent Paradox Governance Gateway",
        "version": "2.0.0",
        "data_root": DATA_ROOT.name,
        "demo_mode": DEMO_MODE,
        "seed_app_url": SEED_APP_BASE_URL,
        "audit_events": audit_service.count_events(),
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/auth/demo-accounts", tags=["Auth"])
def list_demo_accounts():
    return {"accounts": DEMO_ACCOUNTS_PUBLIC}


@app.get("/api/auth/status", tags=["Auth"])
def auth_status():
    return {"registered_accounts": count_registered_accounts()}


@app.post("/api/auth/register", tags=["Auth"], status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest):
    try:
        user = register_account(
            username=payload.username,
            password=payload.password,
            display_name=payload.display_name,
            role=payload.role,
            subject_id=payload.subject_id,
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    audit_service.record_event(
        event_type="AUTH_ACCOUNT_CREATED",
        actor_id=user.user_id,
        subject_id=user.subject_id,
        resource="auth:register",
        action="REGISTER",
        outcome="SUCCESS",
        metadata={"role": user.role, "username": user.username},
    )
    return {"user": user.to_public_dict(), "message": "Account created successfully. Please sign in."}


@app.post("/api/auth/login", tags=["Auth"])
def login(payload: LoginRequest):
    user = authenticate_user(payload.username, payload.password)
    if user is None:
        audit_service.record_event(
            event_type="AUTH_LOGIN_FAILED",
            actor_id=payload.username,
            resource="auth:login",
            action="LOGIN",
            outcome="DENY",
            metadata={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    token = create_access_token(user)
    audit_service.record_event(
        event_type="AUTH_LOGIN",
        actor_id=user.user_id,
        resource="auth:login",
        action="LOGIN",
        outcome="SUCCESS",
        session_id=user.session_id,
        metadata={"role": user.role},
    )
    return {"access_token": token, "token_type": "bearer", "user": user.to_public_dict()}


@app.get("/api/auth/me", tags=["Auth"])
def auth_me(user: AuthenticatedUser = Depends(get_current_user)):
    return {"user": user.to_public_dict()}


# ---------------------------------------------------------
# Member 1: Consent Intelligence & PBAC/ABAC Policy Engine
# ---------------------------------------------------------

@app.get("/api/consents/purposes", tags=["Consent Intelligence"])
def list_purposes():
    return {
        "purposes": [
            {
                "purpose": p.value,
                "allowed_fields": list(DEFAULT_PURPOSE_FIELDS[p]),
                **PURPOSE_DESCRIPTIONS[p],
            }
            for p in ConsentPurpose
        ],
        "policy_actions": [
            {"action": act, "purpose": rule["purpose"].value, "required_consent": rule["required_consent"], "allowed_roles": sorted(rule["allowed_roles"])}
            for act, rule in ACTION_POLICY_RULES.items()
        ],
    }


@app.get("/api/consents/users", tags=["Consent Intelligence"])
def list_subjects(
    q: str = Query(default="", max_length=64),
    limit: int = Query(default=30, ge=1, le=100),
    user: AuthenticatedUser | None = Depends(get_optional_user),
):
    if user and user.role == "customer" and user.subject_id:
        return {"users": [u for u in consent_repo.list_users(user.subject_id, 5) if u["id"] == user.subject_id]}
    return {"users": consent_repo.list_users(q, limit)}


def _build_enriched_consent_overview(user_id: str) -> dict[str, Any]:
    if not consent_repo.user_exists(user_id):
        raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")
    purposes = []
    for p in ConsentPurpose:
        rec = consent_repo.get_enriched_record(user_id, p)
        meta = PURPOSE_DESCRIPTIONS[p]
        purposes.append({
            "purpose": p.value,
            "label": meta["label"],
            "description": meta["description"],
            "legal_basis": meta["legal_basis"],
            "data_categories": meta["data_categories"],
            "downstream_systems": meta["downstream_systems"],
            "allowed_fields": list(DEFAULT_PURPOSE_FIELDS[p]),
            "fields": rec["covered_fields"] if rec else list(DEFAULT_PURPOSE_FIELDS[p]),
            "status": (
                "EXPIRED" if (rec and rec.get("is_expired"))
                else rec["status"] if rec
                else "NEVER_ASKED"
            ),
            "version": rec["version"] if rec else 0,
            "granted_at": rec["granted_at"] if rec else None,
            "withdrawn_at": rec["withdrawn_at"] if rec else None,
            "expires_at": rec["expires_at"] if rec else None,
            "updated_at": rec["updated_at"] if rec else None,
            "actor": rec["actor"] if rec else None,
            "is_expired": bool(rec and rec.get("is_expired")),
        })
    return {
        "user_id": user_id,
        "purposes": purposes,
        "history": consent_repo.get_audit_history(user_id)[:30],
        "propagations": consent_repo.get_propagations(user_id, limit=30),
    }


@app.get("/api/consents/me", tags=["Consent Intelligence"])
def get_my_consents(user: AuthenticatedUser = Depends(get_current_user)):
    target = user.subject_id or "user_402"
    return _build_enriched_consent_overview(target)


@app.get("/api/consents/{user_id}", tags=["Consent Intelligence"])
def get_enriched_consents(user_id: str, user: AuthenticatedUser | None = Depends(get_optional_user)):
    if user is not None:
        ensure_subject_access(user, user_id)
    return _build_enriched_consent_overview(user_id)


@app.post("/api/consents", tags=["Consent Intelligence"])
def grant_consent_v2(payload: UnifiedGrantRequest, user: AuthenticatedUser = Depends(get_current_user)):
    target_user = payload.user_id or user.subject_id or "user_402"
    ensure_subject_access(user, target_user)
    fields = payload.fields or list(DEFAULT_PURPOSE_FIELDS[payload.purpose])
    try:
        res = consent_service.grant(
            GrantConsentRequest(
                user_id=target_user,
                purpose=payload.purpose,
                fields=fields,
                actor=user.user_id,
                source=payload.source,
            )
        )
        return {**res.model_dump(mode="json"), "overview": _build_enriched_consent_overview(target_user)}
    except UnknownUserError:
        raise HTTPException(status_code=404, detail="User not found.")
    except (InvalidConsentFieldsError, PurposeNotConfiguredError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/consents/{purpose}/withdraw", tags=["Consent Intelligence"])
def withdraw_consent_v2(
    purpose: ConsentPurpose,
    user_id: str = Query(default=""),
    user: AuthenticatedUser = Depends(get_current_user),
):
    target_user = user_id or user.subject_id or "user_402"
    ensure_subject_access(user, target_user)
    try:
        res = consent_service.withdraw(
            WithdrawConsentRequest(
                user_id=target_user,
                purpose=purpose,
                actor=user.user_id,
                source="command_center",
            )
        )
        return {**res.model_dump(mode="json"), "overview": _build_enriched_consent_overview(target_user)}
    except UnknownUserError:
        raise HTTPException(status_code=404, detail="User not found.")
    except PurposeNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/consents/{user_id}/{purpose}/expire-demo", tags=["Consent Intelligence"])
def expire_consent_demo(
    user_id: str,
    purpose: ConsentPurpose,
    user: AuthenticatedUser = Depends(require_roles("admin", "operator")),
):
    if not DEMO_MODE:
        raise HTTPException(status_code=403, detail="Demo expiry simulation disabled.")
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    rec = consent_repo.set_expiry(user_id, purpose, past)
    if rec is None:
        raise HTTPException(status_code=404, detail="Consent record not found. Grant consent first.")
    audit_service.record_event(
        event_type="CONSENT_EXPIRY_SIMULATED",
        actor_id=user.user_id,
        subject_id=user_id,
        purpose=purpose.value,
        resource=f"consent:{user_id}/{purpose.value}",
        action="EXPIRE_DEMO",
        outcome="EXPIRED",
        metadata={"expires_at": past},
    )
    return _build_enriched_consent_overview(user_id)


@app.post("/api/policy/evaluate", tags=["Policy Engine"])
def evaluate_policy(
    payload: PolicyEvaluateRequest,
    user: AuthenticatedUser | None = Depends(get_optional_user),
):
    actor_id = user.user_id if user else "anonymous_evaluator"
    actor_role = payload.actor_role or (user.role if user else "system")
    return policy_engine.evaluate(
        subject_id=payload.subject_id,
        purpose=payload.purpose,
        data_category=payload.data_category,
        action=payload.action,
        actor_id=actor_id,
        actor_role=actor_role,
    )


@app.post("/api/gateway/marketing/send/{user_id}", tags=["Protected Gateway"])
def protected_marketing_send(
    user_id: str,
    user: AuthenticatedUser | None = Depends(get_optional_user),
):
    """Enforces PBAC/ABAC + consent expiry before forwarding to the seed app."""
    actor_id = user.user_id if user else "marketing_gateway"
    actor_role = user.role if user else "marketing_service"
    decision = policy_engine.evaluate(
        subject_id=user_id,
        purpose=ConsentPurpose.MARKETING_SMS.value,
        data_category="contact",
        action="send_marketing",
        actor_id=actor_id,
        actor_role=actor_role,
    )
    if not decision["allowed"]:
        return JSONResponse(
            status_code=403,
            content={
                "blocked": True,
                "detail": f"Blocked by privacy policy: {decision['reason_code']}",
                "policy_decision": decision,
            },
        )
    # Try forwarding to seed_app if running; otherwise return transparent local delivery note
    try:
        code, body = marketing_forwarder.send(user_id)
        return JSONResponse(status_code=code, content={"blocked": False, "policy_decision": decision, **body})
    except Exception:
        return {
            "blocked": False,
            "status": "policy_allowed_seed_offline",
            "message": "Consent verified & policy ALLOWED. (Start seed_app on port 8001 to observe live SMS forwarding.)",
            "policy_decision": decision,
        }


# ---------------------------------------------------------
# Member 2: PII Discovery, Lineage Graph & Erasure API
# ---------------------------------------------------------

@app.get("/api/data-inventory", tags=["Data Governance"])
def get_data_inventory(user: AuthenticatedUser = Depends(require_roles("admin", "operator", "responder"))):
    return discover_data_inventory()


@app.get("/api/lineage/{user_id}", tags=["Data Governance"])
def get_user_lineage_graph(user_id: str, user: AuthenticatedUser = Depends(get_current_user)):
    ensure_subject_access(user, user_id)
    return build_lineage_graph(user_id)


@app.get("/api/erasure/requests", tags=["Data Erasure V2"])
def api_list_erasure_requests(user: AuthenticatedUser = Depends(get_current_user)):
    all_reqs = list_all_erasure_requests()
    if user.role == "customer" and user.subject_id:
        all_reqs = [r for r in all_reqs if r["user_id"] == user.subject_id]
    return {"requests": all_reqs}


@app.post("/api/erasure/requests", tags=["Data Erasure V2"], status_code=201)
def api_create_erasure_request(
    payload: ErasureCreateBody,
    user: AuthenticatedUser = Depends(get_current_user),
):
    identity = {
        k: v
        for k, v in {"user_id": payload.user_id, "email": payload.email, "phone": payload.phone}.items()
        if v
    }
    if not identity and user.subject_id:
        identity = {"user_id": user.subject_id}
    if not identity:
        raise HTTPException(status_code=400, detail="Provide user_id, email, or phone.")
    if user.role == "customer" and identity.get("user_id") and identity["user_id"] != user.subject_id:
        raise HTTPException(status_code=403, detail="Customers may only submit erasure requests for themselves.")

    result = create_erasure_request(
        identity=identity,
        requested_by=user.user_id,
        reason=payload.reason,
    )
    if result["status"] == "NOT_FOUND":
        raise HTTPException(status_code=404, detail="No matching user found.")
    if result["status"] == "AMBIGUOUS":
        raise HTTPException(status_code=409, detail="Identity is ambiguous.")

    # Auto-generate preview immediately so UI has rich lineage + exceptions
    preview = preview_erasure_request(result["request_id"])
    audit_service.record_event(
        event_type="ERASURE_REQUESTED",
        actor_id=user.user_id,
        subject_id=result["user_id"],
        purpose="data_erasure",
        resource=f"erasure:{result['request_id']}",
        action="CREATE_AND_PREVIEW",
        outcome="PREVIEWED",
        metadata={"locations_found": len(preview["preview"]["locations"])},
    )
    return get_erasure_request(result["request_id"])


@app.get("/api/erasure/requests/{request_id}", tags=["Data Erasure V2"])
def api_get_erasure_request(request_id: str, user: AuthenticatedUser = Depends(get_current_user)):
    try:
        req = get_erasure_request(request_id)
        ensure_subject_access(user, req["user_id"])
        return req
    except RequestNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/erasure/requests/{request_id}/execute", tags=["Data Erasure V2"])
def api_execute_erasure(
    request_id: str,
    user: AuthenticatedUser = Depends(require_roles("admin", "operator")),
):
    try:
        return execute_approved_erasure(
            request_id,
            authorized_by=user.user_id,
            audit_service=audit_service,
        )
    except RequestNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RequestConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/erasure/requests/{request_id}/certificate", tags=["Data Erasure V2"])
def api_get_certificate(request_id: str, user: AuthenticatedUser = Depends(get_current_user)):
    try:
        req = get_erasure_request(request_id)
        ensure_subject_access(user, req["user_id"])
        return build_signed_certificate(request_id)
    except RequestNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except RequestConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# ---------------------------------------------------------
# Member 3: Cybersecurity Intelligence API
# ---------------------------------------------------------

@app.get("/api/breach/summary", tags=["Cybersecurity Intelligence"])
def breach_summary(user: AuthenticatedUser = Depends(require_roles("admin", "responder", "operator"))):
    return cyber_service.get_summary()


@app.get("/api/breach/incidents", tags=["Cybersecurity Intelligence"])
def breach_incidents(user: AuthenticatedUser = Depends(require_roles("admin", "responder", "operator"))):
    incidents = cyber_service.list_incidents()
    return {"total_incidents": len(incidents), "incidents": incidents}


@app.get("/api/breach/incidents/{incident_id}", tags=["Cybersecurity Intelligence"])
def breach_incident_detail(incident_id: str, user: AuthenticatedUser = Depends(require_roles("admin", "responder", "operator"))):
    inc = cyber_service.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return inc


@app.put("/api/breach/incidents/{incident_id}/status", tags=["Cybersecurity Intelligence"])
def breach_update_status(
    incident_id: str,
    payload: IncidentStatusRequest,
    user: AuthenticatedUser = Depends(require_roles("admin", "responder")),
):
    try:
        updated = cyber_service.update_incident_status(
            incident_id,
            new_status=payload.status,
            actor_id=user.user_id,
            note=payload.note,
            contain_actor=payload.contain_actor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return updated


@app.get("/api/breach/events", tags=["Cybersecurity Intelligence"])
def breach_events(
    limit: int = Query(default=60, ge=1, le=300),
    user: AuthenticatedUser = Depends(require_roles("admin", "responder", "operator")),
):
    return {"events": cyber_service.list_events(limit=limit)}


@app.post("/api/breach/events/ingest", tags=["Cybersecurity Intelligence"])
def breach_ingest_event(
    payload: IncidentIngestRequest,
    user: AuthenticatedUser = Depends(require_roles("admin", "responder")),
):
    return cyber_service.ingest_event(
        actor_id=payload.actor_id,
        method=payload.method,
        endpoint=payload.endpoint,
        rows_accessed=payload.rows_accessed,
        session_id=payload.session_id,
        occurred_at=payload.occurred_at,
        metadata=payload.metadata,
    )


@app.post("/api/breach/sync-logs", tags=["Cybersecurity Intelligence"])
def breach_sync_logs(user: AuthenticatedUser = Depends(require_roles("admin", "responder"))):
    return cyber_service.sync_access_logs()


@app.post("/api/breach/simulate-export", tags=["Cybersecurity Intelligence"])
def breach_simulate_export(
    payload: SimulateExportRequest,
    user: AuthenticatedUser = Depends(require_roles("admin", "responder")),
):
    if not DEMO_MODE:
        raise HTTPException(status_code=403, detail="Simulation disabled outside demo mode.")
    try:
        return cyber_service.simulate_bulk_export_attack(
            actor_id=payload.actor_id,
            table=payload.table,
            row_limit=payload.row_limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/breach/contained-actors", tags=["Cybersecurity Intelligence"])
def breach_contained_actors(user: AuthenticatedUser = Depends(require_roles("admin", "responder"))):
    return {"contained_actors": cyber_service.list_contained_actors()}


@app.post("/api/breach/contained-actors/{actor_id}/release", tags=["Cybersecurity Intelligence"])
def breach_release_actor(
    actor_id: str,
    user: AuthenticatedUser = Depends(require_roles("admin", "responder")),
):
    released = cyber_service.release_actor(actor_id, released_by=user.user_id)
    if not released:
        raise HTTPException(status_code=404, detail="Active contained actor not found.")
    return released


@app.get("/api/breach/ml-metrics", tags=["Cybersecurity Intelligence"])
def breach_ml_metrics(user: AuthenticatedUser = Depends(require_roles("admin", "responder", "operator"))):
    return cyber_service.evaluate_ml_model()


# ---------------------------------------------------------
# Executive Governance Report Center
# ---------------------------------------------------------

@app.get("/api/reports/executive", tags=["Reports"])
def executive_report(user: AuthenticatedUser = Depends(require_roles("admin", "responder", "operator"))):
    inv = discover_data_inventory()
    consents = consent_repo.get_summary_metrics()
    erasure_reqs = list_all_erasure_requests(limit=200)
    breach_sum = cyber_service.get_summary()
    incidents = cyber_service.list_incidents()
    ml_eval = cyber_service.evaluate_ml_model()
    audit_ver = audit_service.verify_chain()

    return {
        "report_title": "The Consent Paradox — Executive Privacy Governance Report",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": user.display_name,
        "data_root": DATA_ROOT.name,
        "disclaimer": (
            "Prototype governance assessment on synthetic data. Not a legal compliance "
            "certification. Immutable backups, statutory orders, and append-only logs are "
            "reported transparently as exceptions."
        ),
        "consent_summary": consents,
        "pii_inventory_summary": {
            "total_sources": inv["total_sources"],
            "total_records_scanned": inv["total_records_scanned"],
            "pii_type_distribution": inv["pii_type_distribution"],
            "sources": inv["sources"],
        },
        "erasure_summary": {
            "total_requests": len(erasure_reqs),
            "verified": sum(1 for r in erasure_reqs if r["status"] == "VERIFIED"),
            "partial_exceptions": sum(1 for r in erasure_reqs if r["status"] == "PARTIAL_EXCEPTION"),
            "pending_previewed": sum(1 for r in erasure_reqs if r["status"] in {"REQUESTED", "PREVIEWED"}),
            "requests": [
                {
                    "request_id": r["request_id"],
                    "user_id": r["user_id"],
                    "status": r["status"],
                    "requested_at": r["requested_at"],
                    "completed_at": r["completed_at"],
                    "locations_mapped": len((r.get("preview") or {}).get("locations", [])),
                }
                for r in erasure_reqs
            ],
        },
        "cybersecurity_summary": {
            **breach_sum,
            "ml_evaluation": ml_eval,
            "top_incidents": incidents[:10],
        },
        "audit_integrity": audit_ver,
    }


# ---------------------------------------------------------
# Audit Integrity & Unified Evidence API
# ---------------------------------------------------------

@app.get("/api/audit/events", tags=["Audit & Evidence"])
def audit_events(
    event_type: str | None = None,
    outcome: str | None = None,
    search: str | None = None,
    limit: int = Query(default=150, ge=1, le=500),
    user: AuthenticatedUser = Depends(get_current_user),
):
    subject_filter = user.subject_id if user.role == "customer" else None
    events = audit_service.list_events(
        event_type=event_type,
        subject_id=subject_filter,
        outcome=outcome,
        search=search,
        limit=limit,
    )
    return {"total": len(events), "events": events}


@app.get("/api/audit/verify", tags=["Audit & Evidence"])
def audit_verify(user: AuthenticatedUser = Depends(get_current_user)):
    return audit_service.verify_chain()


@app.post("/api/audit/demo-tamper", tags=["Audit & Evidence"])
def audit_demo_tamper(user: AuthenticatedUser = Depends(require_roles("admin"))):
    if not DEMO_MODE:
        raise HTTPException(status_code=403, detail="Tamper test disabled outside demo mode.")
    return audit_service.simulate_demo_tamper()


@app.post("/api/audit/demo-restore", tags=["Audit & Evidence"])
def audit_demo_restore(user: AuthenticatedUser = Depends(require_roles("admin"))):
    if not DEMO_MODE:
        raise HTTPException(status_code=403, detail="Tamper restore disabled outside demo mode.")
    return audit_service.restore_demo_tamper()


# ---------------------------------------------------------
# Member 4: Unified Command Center Dashboard API
# ---------------------------------------------------------

@app.get("/api/dashboard/summary", tags=["Dashboard"])
def dashboard_summary(user: AuthenticatedUser = Depends(get_current_user)):
    consent_metrics = consent_repo.get_summary_metrics()
    erasure_reqs = list_all_erasure_requests(limit=200)
    if user.role == "customer" and user.subject_id:
        erasure_reqs = [r for r in erasure_reqs if r["user_id"] == user.subject_id]
        my_consents = _build_enriched_consent_overview(user.subject_id)
        return {
            "role": user.role,
            "subject_id": user.subject_id,
            "consent": {
                "granted_records": sum(1 for p in my_consents["purposes"] if p["status"] == "GRANTED"),
                "withdrawn_records": sum(1 for p in my_consents["purposes"] if p["status"] in {"WITHDRAWN", "EXPIRED"}),
                "total_purposes": len(my_consents["purposes"]),
                "by_purpose": {p["purpose"]: {"GRANTED": int(p["status"] == "GRANTED"), "WITHDRAWN": int(p["status"] != "GRANTED")} for p in my_consents["purposes"]},
            },
            "erasure": {
                "total": len(erasure_reqs),
                "pending": sum(1 for r in erasure_reqs if r["status"] in {"REQUESTED", "PREVIEWED"}),
                "completed": sum(1 for r in erasure_reqs if r["status"] in {"VERIFIED", "PARTIAL_EXCEPTION"}),
            },
            "breach": None,
            "audit": audit_service.verify_chain(),
        }

    breach_stats = cyber_service.get_summary()
    audit_status = audit_service.verify_chain()
    inventory = discover_data_inventory()
    return {
        "role": user.role,
        "consent": consent_metrics,
        "erasure": {
            "total": len(erasure_reqs),
            "pending": sum(1 for r in erasure_reqs if r["status"] in {"REQUESTED", "PREVIEWED"}),
            "completed": sum(1 for r in erasure_reqs if r["status"] in {"VERIFIED", "PARTIAL_EXCEPTION"}),
            "blocked": sum(1 for r in erasure_reqs if r["status"] in {"REVIEW_REQUIRED", "EXECUTION_BLOCKED"}),
        },
        "breach": breach_stats,
        "inventory": {
            "total_sources": inventory["total_sources"],
            "total_records_scanned": inventory["total_records_scanned"],
            "pii_types": inventory["pii_type_distribution"],
        },
        "audit": audit_status,
    }


@app.get("/api/dashboard/activity", tags=["Dashboard"])
def dashboard_activity(
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
):
    subject_filter = user.subject_id if user.role == "customer" else None
    return {"activity": audit_service.list_events(subject_id=subject_filter, limit=limit)}
