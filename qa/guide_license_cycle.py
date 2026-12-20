"""Periodic, review-only guide licence checks on the disposable QA store."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os

from qa.clean_foundation_research import require_candidate_epoch, require_scope
from qa.unified_learning_handoff import _digest
from research_task_admission import research_stopped
from task_checkpoint_store import configured_task_checkpoints


@dataclass(frozen=True)
class FixtureObservation:
    """Synthetic evidence admitted only on the disposable QA path."""

    application_id: int
    account_id: int
    checked_at: datetime
    expires_at: datetime | None
    status: str


def _aware(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def _assessment(profile, evidence, at):
    if not profile or profile[2:7] != ("APPROVED", "ACTIVE", "GUIDE", "GUIDE", "VERIFIED"):
        return "HOLD_PROFILE_REVIEW"
    if evidence is None:
        return "HOLD_OFFICIAL_SOURCE_NOT_AUTHORIZED"
    if not isinstance(evidence, FixtureObservation) or (
        evidence.application_id, evidence.account_id
    ) != profile[:2]:
        return "HOLD_EVIDENCE_SCOPE"
    if not _aware(evidence.checked_at) or not timedelta(0) <= at - evidence.checked_at < timedelta(days=1):
        return "HOLD_EVIDENCE_FRESHNESS"
    if evidence.status in {"REVOKED", "REPLACED"}:
        return "REVIEW_LICENSE_" + evidence.status
    if evidence.status != "ACTIVE" or not _aware(evidence.expires_at):
        return "HOLD_LICENSE_STATE_UNKNOWN"
    if evidence.expires_at <= at:
        return "REVIEW_LICENSE_EXPIRED"
    return "QA_CURRENT_EVIDENCE_REVIEW_REQUIRED"


def run_due_check(application_id, *, now=None, fixture=None):
    """Run one daily UTC slot for an explicitly selected QA application.

    Uses the shared checkpoint coordinator and stop control. The only
    retained effect is an advisory receipt. There is no source connector.
    """
    if type(application_id) is not int or not 0 < application_id < 2**63:
        raise ValueError("Invalid guide application identity")
    at = datetime.now(timezone.utc) if now is None else now
    if not _aware(at):
        raise ValueError("Explicit aware review time required")
    if fixture is not None and not isinstance(fixture, FixtureObservation):
        raise ValueError("Synthetic licence observation required")
    require_scope(os.environ)
    store = configured_task_checkpoints()
    epoch = str(require_candidate_epoch(store._ledger))
    day = at.astimezone(timezone.utc).date().isoformat()
    sha = os.environ["GITHUB_SHA"]
    key = f"foundation:guide-license:{application_id}"
    evidence_digest = None
    if fixture is not None:
        evidence_digest = _digest([fixture.application_id, fixture.account_id, fixture.status,
                                   fixture.checked_at.isoformat() if _aware(fixture.checked_at) else None,
                                   fixture.expires_at.isoformat() if _aware(fixture.expires_at) else None])

    def result(state):
        return {"process_id":"13","state":state,"slot":day,"target_sha":sha,"epoch":epoch,
                "profile_mutated":False,"license_confirmed":False,"source_calls":0}

    def snapshot():
        with store._ledger._connect() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            store._ledger._timeouts(conn)
            return conn.execute(
                "SELECT g.id,g.user_id,g.status,u.status,u.role,p.account_type,p.verification_status,"
                "g.card_number,u.session_version FROM public.guide_applications g "
                "JOIN public.users u ON u.id=g.user_id "
                "LEFT JOIN public.user_identity_profiles p ON p.user_id=u.id WHERE g.id=%s",
                (application_id,),
            ).fetchone()

    with store.catalog_execution_guard(key) as acquired:
        if not acquired or research_stopped():
            return result("HOLD_STOPPED" if acquired else "HOLD_BUSY")
        profile = snapshot()
        assessment = _assessment(profile, fixture, at)
        prior = store.current(key)
        if prior:
            saved = prior["payload"]
            if saved.get("epoch") != epoch or saved.get("target_sha") != sha:
                return result("HOLD_CHECKPOINT_SCOPE")
            if saved["slot"] > day:
                return result("HOLD_OUT_OF_ORDER_SLOT")
            if saved["slot"] == day:
                if saved["profile_snapshot_sha256"] != _digest(profile):
                    return result("HOLD_PROFILE_CHANGED")
                if saved.get("evidence_sha256") != evidence_digest:
                    return result("HOLD_SLOT_EVIDENCE_CHANGED")
                # One UTC slot may span the expiry or freshness boundary of
                # the same evidence. Retain the original receipt as history.
                if saved.get("state") != assessment:
                    return {**result("HOLD_SLOT_ASSESSMENT_CHANGED"),
                            "current_assessment":assessment,
                            "retained_checkpoint_revision":prior["revision"]}
                return {**saved,"checkpoint_revision":prior["revision"],"replayed":True}
        receipt = {**result(assessment),
                   "evidence_scope":"QA_SYNTHETIC_ONLY" if fixture is not None else "NO_AUTHORIZED_SOURCE",
                   "profile_snapshot_sha256":_digest(profile),"evidence_sha256":evidence_digest}
        if snapshot() != profile:
            return result("HOLD_PROFILE_CHANGED")
        if research_stopped():
            return result("HOLD_STOPPED")
        revision = prior["revision"] if prior else 0
        if store.append(key, receipt, expected_revision=revision) != "COMMITTED":
            return result("HOLD_CHECKPOINT_RETRY")
        return {**receipt,"checkpoint_revision":revision+1,"replayed":False}


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("application_id", type=int)
    print(json.dumps(run_due_check(parser.parse_args().application_id), sort_keys=True))
