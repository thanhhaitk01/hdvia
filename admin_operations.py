"""Read-only operational evidence for the administration pages."""

import os
from datetime import datetime, timezone

from vercel_automation_tick import PERIOD_SECONDS
from vercel_process_routing import read_receipts, routing_report


JOB_STATES = {"PENDING", "RUNNING", "CANDIDATE", "FAILED", "HOLD"}
CANDIDATE_STATES = {"APPROVED", "CANDIDATE", "ACCEPTED", "REJECTED", "REVIEWED", "PUBLISHED", "HOLD"}


def utc_timestamp(value):
    if isinstance(value, str) and len(value) <= 40:
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.tzinfo is None:
        return None
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def storage_backend(connection):
    return "postgres" if getattr(connection, "backend", "sqlite") == "postgres" else "sqlite"


def automation_status(db, env):
    receipt = read_receipts(db, include_history=True)
    last_success_slot = receipt.pop("last_success_slot", None)
    last_success_window = (utc_timestamp(datetime.fromtimestamp(last_success_slot * PERIOD_SECONDS, timezone.utc))
                           if last_success_slot is not None else None)
    report = routing_report(env, receipt)
    return {
        "gate_open": env.get("HDVIA_AUTOMATION_STOP") == "0",
        "native_owner": report["native_owner"],
        "native_enabled": report["native_enabled"],
        "weather_work": report["weather_work"],
        "receipt_state": report["tick_receipt"]["state"],
        "last_success_window": last_success_window,
        "processes": {row["id"]: row["runtime_state"] for row in report["processes"]},
    }


def _status_counts(rows, allowed):
    counts = {}
    for row in rows:
        status = row["status"] if row["status"] in allowed else "UNKNOWN"
        counts[status] = counts.get(status, 0) + row["n"]
    return counts


def learning_status(db):
    report = {"ok": False, "backend": "unavailable", "state": "HOLD_QUEUE_UNAVAILABLE",
              "jobs": {}, "candidates": {}, "last_success_at": None,
              "adaptive_memory": {"state": "NOT_OBSERVED"},
              "publication_policy": "REFERENCE_ONLY until validation/review"}
    connection = None
    try:
        connection = db()
        backend = storage_backend(connection)
        if backend == "postgres":
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            connection.execute("SET LOCAL statement_timeout = '2s'")
        else:
            connection.execute("BEGIN")
        jobs = connection.execute("SELECT status, COUNT(*) AS n FROM knowledge_update_jobs GROUP BY status").fetchall()
        candidates = connection.execute("SELECT status, COUNT(*) AS n FROM knowledge_candidates GROUP BY status").fetchall()
        last = connection.execute("""SELECT MAX(c.created_at) AS created_at FROM knowledge_candidates c
            JOIN knowledge_update_jobs j ON j.id=c.job_id WHERE j.status='CANDIDATE'""").fetchone()
        report.update(ok=True, backend=backend, state="QUEUE_OBSERVED",
                      jobs=_status_counts(jobs, JOB_STATES), candidates=_status_counts(candidates, CANDIDATE_STATES),
                      last_success_at=utc_timestamp(last["created_at"] if last else None))
    except Exception:
        return report
    finally:
        if connection is not None:
            connection.close()
    if os.getenv("VERCEL_ENV") == "production" and os.getenv("HDVIA_AUTOMATION_STOP") == "0":
        try:
            from guide_cycle import admin_report
            report["practice"] = admin_report()
        except Exception:
            report["practice"] = {"state": "UNAVAILABLE"}
    return report
