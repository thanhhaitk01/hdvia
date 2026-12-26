"""Read-only diagnostics for a stopped QA worker. Never authorizes dispatch."""
import json
import os
from pathlib import Path
import re
import subprocess
from uuid import UUID

from knowledge_ledger import configured_postgres
from qa.preview_unified_preflight import CarryoverRequired, inspect_worker, require_worker_permissions
from task_checkpoint_store import PostgresTaskCheckpoints


def checkout_matches(root, sha):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=root, text=True, timeout=15, stderr=subprocess.DEVNULL
        ).strip()
    return git("rev-parse", "HEAD") == sha and not git("status", "--porcelain", "--untracked-files=all")


def target_matches(ledger, env):
    """Parse the exact cached DSN with the worker's driver, without opening a socket."""
    if any(env.get(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGPORT")):
        return False
    config = ledger._driver.conninfo.conninfo_to_dict(ledger._dsn)
    host = config.get("host", "")
    return (bool(re.fullmatch(r"[a-zA-Z0-9.-]+", host))
            and host.lower() == env["HDVIA_QA_EXPECTED_HOST"].lower()
            and config.get("dbname") == env["HDVIA_QA_EXPECTED_DATABASE"]
            and config.get("user") == env["HDVIA_QA_EXPECTED_WORKER_ROLE"]
            and config.get("port", "5432") == "5432"
            and config.get("sslmode") in ("require", "verify-ca", "verify-full")
            and not any(key in config for key in ("hostaddr", "service", "options")))


def inventory_failure(report, exc):
    # Whitelist the diagnostic, never forward database errors or credentials.
    if isinstance(exc, CarryoverRequired):
        return dict(report, reason="CHECKPOINT_64_REQUIRED")
    return report


def inventory_counts_match(counts):
    # Preserve revoked extras. New public revisions need independent review.
    return (0 < counts["expected_public_records"] <= counts["expected_records"]
            and counts["exact_expected"] == counts["expected_records"]
            and counts["current_public_records"] == counts["expected_public_records"]
            and counts["current_records"] >= counts["expected_records"])


def inspect_stopped(root):
    env = os.environ
    sha = env.get("HDVIA_UNIFIED_PREVIEW_SHA", "")
    report = dict(state="HOLD", stage="scope", execution_authorized=False,
                  publication_authorized=False, deployment_authorized=False,
                  web_acceptance="PENDING", production_write=False)
    required = {"VERCEL_ENV": "qa", "HDVIA_AUTOMATION_STOP": "1",
                "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "postgres",
                "HDVIA_TASK_CHECKPOINT_BACKEND": "postgres"}
    missing = [k for k, v in required.items() if env.get(k) != v]
    for key in ("HDVIA_QA_KNOWLEDGE_DATABASE_URL", "HDVIA_QA_EXPECTED_WORKER_ROLE",
                "HDVIA_QA_EXPECTED_HOST", "HDVIA_QA_EXPECTED_DATABASE"):
        if not env.get(key, "").strip():
            missing.append(key)
    if not re.fullmatch("[0-9a-f]{40}", sha):
        missing.append("HDVIA_UNIFIED_PREVIEW_SHA")
    if env.get("GITHUB_ACTIONS") == "true" and env.get("GITHUB_SHA") != sha:
        missing.append("GITHUB_SHA")
    try:
        expected_epoch = UUID(env.get("HDVIA_QA_EXPECTED_EPOCH", ""))
        if not expected_epoch.int:
            raise ValueError
    except ValueError:
        missing.append("HDVIA_QA_EXPECTED_EPOCH")
    if missing:
        return dict(report, unmet=missing)
    other_connections = ("HDVIA_RUNTIME_DATABASE_URL", "HDVIA_PRODUCTION_KNOWLEDGE_READ_URL",
                         "DATABASE_URL", "NEON_DATABASE_URL", "HDVIA_PREVIEW_DATABASE_URL",
                         "NEON_POSTGRES_URL", "NEON_DATABASE_URL_UNPOOLED", "POSTGRES_URL",
                         "POSTGRES_PRISMA_URL", "SUPABASE_DB_URL")
    if (any(env.get(k) for k in other_connections)
            or env.get("HDVIA_PRODUCTION_LEDGER_READ", "0") != "0"):
        return report
    report["candidate_sha"] = sha
    try:
        report["stage"] = "checkout"
        if not checkout_matches(root, sha):
            return report
        report["stage"] = "reader"
        ledger = configured_postgres()
        report["stage"] = "target"
        if not target_matches(ledger, env):
            return report
        report["stage"] = "worker_permissions"
        require_worker_permissions(ledger, expected_role=env["HDVIA_QA_EXPECTED_WORKER_ROLE"])
        report["stage"] = "ledger_version"
        version = ledger.scoped_version()
        if (not version or len(version) != 2 or version[0] != expected_epoch
                or type(version[1]) is not int or version[1] < 0):
            return report
        report["stage"] = "checkpoint_and_reviewed_inventory"
        check = inspect_worker(root, ledger, PostgresTaskCheckpoints(ledger), sha)
        alignment = check["alignment"]
        keys = ("expected_records", "current_records", "expected_public_records",
                "current_public_records", "exact_expected")
        if any(type(alignment.get(k)) is not int or alignment[k] < 0 for k in keys):
            return report
        report["counts"] = {k: alignment[k] for k in keys}
        if (not all(check.get(k) is True for k in ("ledger_preflight_pass", "schema_present",
                                                    "checkpoint_read"))
                or alignment.get("all_expected_exact") is not True
                or not inventory_counts_match(alignment)):
            return report
        report["stage"] = "recheck"
        if (env.get("HDVIA_AUTOMATION_STOP") != "1" or ledger.scoped_version() != version
                or not checkout_matches(root, sha)):
            return report
        report.update(state="INVENTORY_MATCH_ONLY", stage="complete", generation=version[1])
    except Exception as exc:
        return inventory_failure(report, exc)
    return report


def main():
    report = inspect_stopped(Path(__file__).resolve().parents[1])
    print(json.dumps(report, sort_keys=True))
    return 0 if report["state"] == "INVENTORY_MATCH_ONLY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
