"""Exact 1.0 branch offline application acceptance lane.

Runs existing application/policy regression tests without source network
access. No live worker, source grant, database migration or release approval.
The isolated PostgreSQL integration tests run separately in the existing CI.
"""
import os
import json
import re
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TESTS=(
    "tests/test_app_contract.py",
    "tests/test_auth_registration_flow_2_4_1.py",
    "tests/test_approved_shell_contract.py",
    "tests/test_auto_verification_policy.py",
    "tests/test_identity_authorization_db_integration.py",
    "tests/test_identity_authorization_hardening_2_4_1.py",
    "tests/test_championship_rules.py",
    "tests/test_weather_shared.py",
    "tests/test_weather_routing_boundary.py",
    "tests/test_learning_queue_scope_identity.py",
    "tests/test_learning_verified_scope.py",
    "tests/test_quick_incident_policy.py",
    "tests/test_language_interaction_engine.py",
)

def require_scope(env,sha):
    if (not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha)
            or env.get("GITHUB_SHA")!=sha
            or env.get("GITHUB_REF")!="refs/heads/1.0"
            or env.get("GITHUB_EVENT_NAME")!="push"
            or env.get("GITHUB_ACTIONS")!="true"
            or env.get("GITHUB_REPOSITORY")!="thanhhaitk01/hdvia"
            or env.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND")!="file"
            or env.get("HDVIA_TASK_CHECKPOINT_BACKEND")!="file"
            or env.get("VERCEL_ENV") not in (None,"","qa")
            or any(env.get(k) for k in (
                "VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL",
                "NEON_POSTGRES_URL","NEON_DATABASE_URL_UNPOOLED",
                "POSTGRES_PRISMA_URL","SUPABASE_DB_URL",
                "HDVIA_PREVIEW_DATABASE_URL","HDVIA_QA_KNOWLEDGE_DATABASE_URL"))):
        raise RuntimeError("Exact isolated 1.0 CI scope required")

TECHNICAL_STEPS=("checkout_identity","version_contract","research_sync",
                 "application_events","disposable_postgres")
STEP_OUTCOMES={"success","failure","cancelled","skipped"}

def technical_receipt(env,sha,*,baseline_bundle,report,outcomes):
    """Summarize exact-checkout technical evidence; never authorize a phase.

    The caller obtains outcomes from GitHub Actions' step context, not from
    a worker's self-assessment. Inventory is not per-process runtime proof.
    """
    require_scope(env,sha)
    if (not isinstance(outcomes,dict) or set(outcomes)!=set(TECHNICAL_STEPS)
            or any(v not in STEP_OUTCOMES for v in outcomes.values())):
        raise ValueError("Invalid technical step outcomes")
    from hdvia_process_registry import BRAIN_HANDOFFS, ABILITY_GROUPS, PROCESS_IDS, owner_for, technology_inventory
    expected={"brain_capabilities":8,"support_departments":5,
              "ability_groups":12,"processes":28,"handoff_contracts":11,"technology_groups":10}
    if (not isinstance(report,dict)
            or report.get("release")!="1.0.0"
            or any(report.get(k)!=v for k,v in expected.items())
            or report.get("installed_versions_checked") is not True
            or report.get("retired_operational_state_absent") is not True
            or report.get("runtime_verified") is not False
            or report.get("release_authorized") is not False):
        raise ValueError("Invalid foundation version report")
    bundle=report.get("bundle_sha256")
    if not isinstance(bundle,str) or not re.fullmatch(r"[0-9a-f]{64}",bundle):
        raise ValueError("Invalid foundation fingerprint")
    unchanged=bundle==baseline_bundle
    passed=unchanged and all(v=="success" for v in outcomes.values())
    return {"mode":"EXACT_1_0_OFFLINE_TECHNICAL_RECEIPT","sha":sha,
            "bundle_sha256":bundle,"bundle_unchanged":unchanged,
            "technical_steps":dict(outcomes),
            "technical_state":"TECHNICAL_CHECKS_PASSED" if passed else "HOLD_TECHNICAL_CHECKS",
            "packaged_operational_knowledge_empty":True,
            "inventory":expected,
            "processes":[{"id":pid,**owner_for(pid),"runtime_state":"NOT_OBSERVED"}
                         for pid in PROCESS_IDS],
            "ability_groups":{name:list(ids) for name,ids in ABILITY_GROUPS.items()},
            "handoffs":[{"from":a,"to":b,"contract":contract,"acceptance":"NOT_VERIFIED"}
                        for a,b,contract in BRAIN_HANDOFFS],
            "technology_groups":technology_inventory(),
            "reference_separation":"REVIEW_REQUIRED",
            "data_acquisition_authorized":False,"publication_authorized":False,
            "production_write":False,"deployment_authorized":False,
            "runtime_verified":False,"formal_acceptance":"NOT_VERIFIED",
            "release_authorized":False}

def main():
    sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    require_scope(os.environ,sha)
    import sys
    if sys.argv[1:]==["--receipt"]:
        from qa.foundation_version_contract import inspect
        report=inspect(ROOT,installed=True)
        result=technical_receipt(os.environ,sha,
            baseline_bundle=os.environ.get("HDVIA_QA_BASELINE_BUNDLE"),
            report=report,
            outcomes={name:os.environ.get("HDVIA_QA_"+name.upper(),"skipped")
                      for name in TECHNICAL_STEPS})
        print("HDVIA_TECHNICAL_RECEIPT "+json.dumps(result,sort_keys=True))
        return 0 if result["technical_state"]=="TECHNICAL_CHECKS_PASSED" else 1
    if sys.argv[1:]:
        raise ValueError("Unknown clean CI argument")
    import pytest
    from selfqa_feedback_loop import offline
    with offline():
        return int(pytest.main(["-q",*TESTS]))

if __name__=="__main__":
    raise SystemExit(main())
