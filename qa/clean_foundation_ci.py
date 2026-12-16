"""Exact 1.0 branch offline application acceptance lane.

Runs existing application/policy regression tests without source network
access. No live worker, source grant, database migration or release approval.
The isolated PostgreSQL integration tests run separately in the existing CI.
"""
import os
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

def main():
    sha=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    require_scope(os.environ,sha)
    import pytest
    from selfqa_feedback_loop import offline
    with offline():
        return int(pytest.main(["-q",*TESTS]))

if __name__=="__main__":
    raise SystemExit(main())
