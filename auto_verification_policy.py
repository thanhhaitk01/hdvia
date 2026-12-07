"""Phase 3: fail-closed verification policy; pure shadow decision, no DB writes.

Only a future authorized server-side registry connector may construct Evidence.
Never bind this object directly to HTTP request fields or Gemini output.
All inputs in CI are synthetic. No real identity documents are collected here.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

PARTNER_TYPES = frozenset({"TOUR_OPERATOR", "TRANSPORT", "HOTEL", "RESTAURANT", "SHOPPING"})
REVIEW_TYPES = PARTNER_TYPES | {"GUIDE"}
AUTO_REVIEW_TYPES = REVIEW_TYPES - {"SHOPPING"}
COMMON = frozenset({"identity_match", "ownership_verified", "document_authentic", "credential_unique", "scope_match"})
REQUIRED = {
    "GUIDE": COMMON | {"guide_registry_match", "license_valid"},
    **{kind: COMMON | {"business_registry_match", "business_active", "representation_verified", "sector_requirements_met"} for kind in PARTNER_TYPES},
}

@dataclass(frozen=True)
class Evidence:
    # Derived only from authorized connectors, not self declarations.
    application_id: int
    account_id: int
    account_type: str
    checked_at: datetime
    checks: frozenset[str]
    conflicting: bool = False

@dataclass(frozen=True)
class ReviewContext:
    application_id: int
    account_id: int
    account_type: str
    user_status: str
    current_role: str
    application_status: str
    verification_status: str
    moderator_hold: bool = True
    permanent_ban: bool = True
    source_authorized: bool = False

@dataclass(frozen=True)
class Decision:
    status: str
    reason: str
    candidate_role: Optional[str] = None

def assess(context: ReviewContext, evidence: Optional[Evidence], *, now: datetime) -> Decision:
    # An automated worker never lifts administrator actions or grants admin roles.
    if context.moderator_hold is not False or context.permanent_ban is not False:
        return Decision("MANUAL_REVIEW", "MODERATOR_LOCK")
    if context.user_status != "ACTIVE" or context.current_role != "USER":
        return Decision("MANUAL_REVIEW", "ACCOUNT_NOT_ELIGIBLE")
    if context.application_status != "PENDING_REVIEW" or context.verification_status != "PENDING":
        return Decision("MANUAL_REVIEW", "NOT_PENDING")
    if context.account_type not in REVIEW_TYPES:
        return Decision("MANUAL_REVIEW", "UNKNOWN_SCOPE")
    # Tourism shopping is assisted review: HDVIA may collect leads, but the
    # owner/admin makes the decision, including for household businesses.
    if context.account_type == "SHOPPING":
        return Decision("MANUAL_REVIEW", "SHOPPING_ADMIN_REVIEW_REQUIRED")
    if context.source_authorized is not True or not isinstance(evidence, Evidence):
        return Decision("MANUAL_REVIEW", "OFFICIAL_EVIDENCE_UNAVAILABLE")
    if (evidence.application_id, evidence.account_id, evidence.account_type) != (context.application_id, context.account_id, context.account_type):
        return Decision("MANUAL_REVIEW", "EVIDENCE_SCOPE_MISMATCH")
    if evidence.conflicting is not False:
        return Decision("MANUAL_REVIEW", "EVIDENCE_CONFLICT")
    if not isinstance(now, datetime) or now.tzinfo is None or not isinstance(evidence.checked_at, datetime) or evidence.checked_at.tzinfo is None:
        return Decision("MANUAL_REVIEW", "INVALID_EVIDENCE_TIME")
    age = now - evidence.checked_at
    if age < timedelta(0) or age > timedelta(hours=24):
        return Decision("MANUAL_REVIEW", "EVIDENCE_STALE")
    if not isinstance(evidence.checks, frozenset) or not REQUIRED[context.account_type].issubset(evidence.checks):
        return Decision("MANUAL_REVIEW", "REQUIRED_CHECKS_MISSING")
    return Decision("ELIGIBLE_SHADOW_ONLY", "ALL_REQUIRED_CHECKS_PRESENT", "GUIDE" if context.account_type == "GUIDE" else "PARTNER")

# Deliberately no grant, reject, revoke, ban, delete or reactivation methods.
# A live worker must re-read account/application locks and apply a conditional
# atomic update + audit event; without those controls it cannot be enabled.
