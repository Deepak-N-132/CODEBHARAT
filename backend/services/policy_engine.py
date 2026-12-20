"""PBAC/ABAC policy evaluation engine over subject, purpose, data category, action, and consent state."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.schemas.consent import ConsentPurpose
from backend.services.sqlite_consent_repository import PURPOSE_DESCRIPTIONS, SQLiteConsentRepository


POLICY_VERSION = "2026.1"

ACTION_POLICY_RULES: dict[str, dict[str, Any]] = {
    "send_marketing": {
        "purpose": ConsentPurpose.MARKETING_SMS,
        "required_consent": True,
        "allowed_roles": {"admin", "operator", "system", "marketing_service"},
        "allowed_categories": {"contact", "profile"},
    },
    "export_bulk": {
        "purpose": ConsentPurpose.ANALYTICS,
        "required_consent": True,
        "allowed_roles": {"admin"},
        "allowed_categories": {"telemetry", "location"},
    },
    "fulfill_order": {
        "purpose": ConsentPurpose.ORDER_SERVICE,
        "required_consent": False,  # Contract legal basis allowed unless restricted
        "allowed_roles": {"admin", "operator", "system"},
        "allowed_categories": {"contact", "shipping", "transactional"},
    },
    "respond_ticket": {
        "purpose": ConsentPurpose.SUPPORT_RESPONSE,
        "required_consent": True,
        "allowed_roles": {"admin", "operator", "responder", "system"},
        "allowed_categories": {"contact", "support_text"},
    },
    "analytics_profile": {
        "purpose": ConsentPurpose.ANALYTICS,
        "required_consent": True,
        "allowed_roles": {"admin", "operator", "system"},
        "allowed_categories": {"location", "telemetry"},
    },
    "read_profile": {
        "purpose": ConsentPurpose.ORDER_SERVICE,
        "required_consent": False,
        "allowed_roles": {"admin", "operator", "responder", "customer"},
        "allowed_categories": {"contact", "profile", "shipping"},
    },
}


class PolicyEngine:
    def __init__(self, consent_repo: SQLiteConsentRepository, audit_service=None):
        self.consent_repo = consent_repo
        self.audit_service = audit_service

    def evaluate(
        self,
        *,
        subject_id: str,
        purpose: str,
        data_category: str,
        action: str,
        actor_id: str,
        actor_role: str = "system",
    ) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc)

        # 1. Verify subject exists
        subject_exists = self.consent_repo.user_exists(subject_id)
        checks.append({
            "check": "subject_exists",
            "passed": subject_exists,
            "detail": f"Subject '{subject_id}' found" if subject_exists else f"Subject '{subject_id}' not found",
        })
        if not subject_exists:
            return self._finalize(
                allowed=False,
                reason_code="SUBJECT_NOT_FOUND",
                matched_policy="subject_existence",
                checks=checks,
                subject_id=subject_id,
                purpose=purpose,
                data_category=data_category,
                action=action,
                actor_id=actor_id,
            )

        # 2. Validate purpose
        try:
            purpose_enum = ConsentPurpose(purpose)
        except ValueError:
            checks.append({"check": "purpose_valid", "passed": False, "detail": f"Unknown purpose '{purpose}'"})
            return self._finalize(
                allowed=False,
                reason_code="UNKNOWN_PURPOSE",
                matched_policy="purpose_registry",
                checks=checks,
                subject_id=subject_id,
                purpose=purpose,
                data_category=data_category,
                action=action,
                actor_id=actor_id,
            )

        purpose_meta = PURPOSE_DESCRIPTIONS[purpose_enum]
        checks.append({
            "check": "purpose_valid",
            "passed": True,
            "detail": f"Purpose '{purpose_enum.value}' registered (legal basis: {purpose_meta['legal_basis']})",
        })

        # 3. Validate data category minimization
        allowed_cats = set(purpose_meta["data_categories"])
        category_ok = data_category in allowed_cats
        checks.append({
            "check": "data_minimization",
            "passed": category_ok,
            "detail": (
                f"Category '{data_category}' permitted for {purpose_enum.value}"
                if category_ok
                else f"Category '{data_category}' outside allowed categories {sorted(allowed_cats)}"
            ),
        })

        # 4. Role authorization (RBAC/ABAC)
        action_rule = ACTION_POLICY_RULES.get(action)
        if action_rule:
            role_ok = actor_role in action_rule["allowed_roles"] or (
                actor_role == "customer" and action == "read_profile" and actor_id == subject_id
            )
            require_consent = bool(action_rule["required_consent"])
        else:
            role_ok = actor_role in {"admin", "operator", "system"}
            require_consent = purpose_meta["legal_basis"] == "CONSENT"
        checks.append({
            "check": "actor_authorization",
            "passed": role_ok,
            "detail": (
                f"Role '{actor_role}' authorized for action '{action}'"
                if role_ok
                else f"Role '{actor_role}' denied for action '{action}'"
            ),
        })

        # 5. Consent state & expiry check
        record = self.consent_repo.get_enriched_record(subject_id, purpose_enum)
        consent_status = record["status"] if record else "NEVER_ASKED"
        is_expired = bool(record and record.get("is_expired"))
        consent_ok = (not require_consent) or (consent_status == "GRANTED" and not is_expired)

        if not require_consent:
            consent_detail = f"Legal basis '{purpose_meta['legal_basis']}' permits processing without opt-in consent"
        elif is_expired:
            consent_detail = f"Consent expired at {record['expires_at']}"
        elif consent_status == "GRANTED":
            consent_detail = f"Active consent v{record['version']} granted"
        elif consent_status == "WITHDRAWN":
            consent_detail = f"Consent withdrawn at {record['withdrawn_at']}"
        else:
            consent_detail = "No consent record exists (default-deny)"

        checks.append({
            "check": "consent_state",
            "passed": consent_ok,
            "detail": consent_detail,
        })

        allowed = category_ok and role_ok and consent_ok
        if allowed:
            reason_code = "POLICY_ALLOW"
        elif not role_ok:
            reason_code = "ROLE_NOT_AUTHORIZED"
        elif not category_ok:
            reason_code = "DATA_MINIMIZATION_DENIED"
        elif is_expired:
            reason_code = "CONSENT_EXPIRED"
        elif consent_status == "WITHDRAWN":
            reason_code = "CONSENT_WITHDRAWN"
        else:
            reason_code = "NO_CONSENT_RECORD"

        return self._finalize(
            allowed=allowed,
            reason_code=reason_code,
            matched_policy=f"pbac:{purpose_enum.value}:{action}",
            checks=checks,
            subject_id=subject_id,
            purpose=purpose_enum.value,
            data_category=data_category,
            action=action,
            actor_id=actor_id,
            consent_status=consent_status,
            consent_version=(record["version"] if record else None),
            evaluated_at=now.isoformat(),
        )

    def _finalize(
        self,
        *,
        allowed: bool,
        reason_code: str,
        matched_policy: str,
        checks: list[dict[str, Any]],
        subject_id: str,
        purpose: str,
        data_category: str,
        action: str,
        actor_id: str,
        consent_status: str = "UNKNOWN",
        consent_version: int | None = None,
        evaluated_at: str | None = None,
    ) -> dict[str, Any]:
        result = {
            "decision": "ALLOW" if allowed else "DENY",
            "allowed": allowed,
            "reason_code": reason_code,
            "matched_policy": matched_policy,
            "policy_version": POLICY_VERSION,
            "subject_id": subject_id,
            "purpose": purpose,
            "data_category": data_category,
            "action": action,
            "consent_status": consent_status,
            "consent_version": consent_version,
            "evaluated_checks": checks,
            "evaluated_at": evaluated_at or datetime.now(timezone.utc).isoformat(),
        }
        if self.audit_service is not None:
            self.audit_service.record_event(
                event_type="POLICY_EVALUATED",
                actor_id=actor_id,
                subject_id=subject_id,
                purpose=purpose,
                resource=f"policy:{data_category}",
                action=action,
                outcome="ALLOW" if allowed else "DENY",
                metadata={"reason_code": reason_code, "policy": matched_policy},
            )
        return result
