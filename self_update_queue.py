"""Durable claims and candidate retention for the self-update queue."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import re

SELF_UPDATE_LOCK = (1852001, 31)


@contextmanager
def execution_guard(db, *, require_postgres):
    guard = db()
    try:
        if getattr(guard, "backend", None) != "postgres":
            if require_postgres:
                raise RuntimeError("Durable PostgreSQL required")
            yield True
            return
        try:
            guard.execute("SET LOCAL statement_timeout = '3s'")
            result = guard.execute("SELECT pg_try_advisory_xact_lock(?,?) AS acquired", SELF_UPDATE_LOCK).fetchone()
            yield bool(result and result["acquired"] is True)
        finally:
            guard.rollback()
    finally:
        guard.close()


def run_update_queue(db, enrich, limit, *, enabled, now, require_postgres):
    def hold(state):
        return {"ok": False, "status": state, "count": 0, "processed": []}

    if not enabled():
        return hold("HOLD_DISABLED")
    with execution_guard(db, require_postgres=require_postgres) as acquired:
        if not acquired:
            return hold("HOLD_TICK_BUSY")
        if not enabled():
            return hold("HOLD_DISABLED")
        return _run_claimed_queue(db, enrich, limit, enabled, now)


def _run_claimed_queue(db, enrich, limit, enabled, now):
    # Older or disconnected attempts may have reached a provider. Keep them
    # visible for review without sending them back for automatic execution.
    conn = db()
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat(timespec="seconds").replace("+00:00", "Z")
        conn.execute(
            """UPDATE knowledge_update_jobs SET status='HOLD',last_error='STALE_ATTEMPT_REVIEW',updated_at=?
               WHERE status='RUNNING' AND updated_at < ?""", (now(), cutoff),
        )
        held = conn.execute("SELECT COUNT(*) AS n FROM knowledge_update_jobs WHERE status='HOLD'").fetchone()["n"]
        running = conn.execute("SELECT 1 FROM knowledge_update_jobs WHERE status='RUNNING' LIMIT 1").fetchone()
        rows = [] if running else conn.execute(
            "SELECT * FROM knowledge_update_jobs WHERE status='PENDING' ORDER BY id LIMIT ?", (limit,),
        ).fetchall()
        conn.commit()
    finally:
        conn.close()

    if running:
        return {"ok": False, "status": "HOLD_TICK_BUSY", "held": held, "processed": [], "count": 0}

    processed = []
    for row in rows:
        if not enabled():
            break
        conn = db()
        try:
            claimed = conn.execute(
                """UPDATE knowledge_update_jobs SET status='RUNNING',attempts=attempts+1,updated_at=?
                   WHERE id=? AND status='PENDING' AND attempts=?
                     AND NOT EXISTS (SELECT 1 FROM knowledge_update_jobs WHERE status='RUNNING')""",
                (now(), row["id"], row["attempts"]),
            ).rowcount == 1
            conn.commit()
        finally:
            conn.close()
        if not claimed:
            continue

        candidate, status, error = _collect_candidate(enrich, row, enabled)
        status = _settle_candidate(db, row, candidate, status, error, now, enabled)
        if status == "HOLD":
            held += 1
        processed.append({"id": row["id"], "status": status, "candidate_stored": status == "CANDIDATE"})
        if status == "HOLD":
            # An uncertain or throttled attempt must settle before further dispatch.
            break
    stopped = not enabled()
    state = "COMPLETE"
    if stopped:
        state = "HOLD_DISABLED"
    elif held:
        state = "HOLD_RECONCILE"
    elif any(not row["candidate_stored"] for row in processed):
        state = "FAILED"
    return {"ok": state == "COMPLETE", "status": state, "held": held,
            "processed": processed, "count": len(processed)}


def _collect_candidate(enrich, row, enabled):
    if not enabled():
        return None, "HOLD", "HOLD_AUTOMATION_STOPPED"
    try:
        result = enrich(question=row["question"], place=row["place"] or "", domain=row["domain"] or "GENERAL_QA")
        candidate = result.get("candidate")
        if result.get("ok") is True and isinstance(candidate, dict) and candidate:
            payload = json.dumps(candidate, ensure_ascii=False, allow_nan=False)
            return payload, "CANDIDATE", ""
        reason = result.get("status")
        gateway = result.get("gateway")
        attempts = gateway.get("attempts") if isinstance(gateway, dict) else None
        sent = [a for a in attempts if isinstance(a, dict) and a.get("sent") is True] if isinstance(attempts, list) else []
        if any(a.get("http_status") == 429 for a in sent):
            return None, "HOLD", "HOLD_PROVIDER_THROTTLED"
        if sent:
            return None, "HOLD", "HOLD_PROVIDER_RESULT_UNCERTAIN"
        if isinstance(reason, str) and re.fullmatch(r"HOLD_[A-Z0-9_]{1,50}", reason):
            return None, "HOLD", reason
    except Exception:
        # A provider request may have been delivered. Preserve the attempt
        # and leave the exact job held for operator reconciliation.
        return None, "HOLD", "HOLD_PROVIDER_RESULT_UNCERTAIN"
    return None, "FAILED", "AI_UNAVAILABLE"


def _settle_candidate(db, row, candidate, status, error, now, enabled):
    conn = db()
    try:
        stamp = now()
        if not enabled():
            candidate, status, error = None, "HOLD", "HOLD_AUTOMATION_STOPPED"
        attempt = row["attempts"] + 1
        owned = conn.execute(
            """UPDATE knowledge_update_jobs SET status=?,last_error=?,updated_at=?
               WHERE id=? AND status='RUNNING' AND attempts=?""",
            (status, error, stamp, row["id"], attempt),
        ).rowcount == 1
        if owned and candidate is not None:
            stored = conn.execute(
                """INSERT INTO knowledge_candidates(job_id,question,place,domain,payload_json,status,created_at,updated_at)
                   VALUES(?,?,?,?,?,'CANDIDATE',?,?) ON CONFLICT(job_id) DO NOTHING""",
                (row["id"], row["question"], row["place"] or "", row["domain"] or "GENERAL_QA", candidate, stamp, stamp),
            ).rowcount == 1
            if not stored:
                status = "HOLD"
                conn.execute("""UPDATE knowledge_update_jobs SET status='HOLD',last_error='CANDIDATE_CONFLICT'
                                WHERE id=? AND attempts=?""", (row["id"], attempt))
        conn.commit()
        return status if owned else "HOLD"
    finally:
        conn.close()
