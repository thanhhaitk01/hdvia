"""Read-only pressure sample and bounded budgets, never approval to publish."""
import math
import re
import time

CONTRACT = "HDVIA_CAPACITY_V1"
SAMPLE = 128
TTL = 90 * 60
SHA_RE = re.compile(r"[0-9a-f]{40}")
KEYS = ("gap_pending", "gap_staged", "gap_retest", "gap_failed",
        "public_candidates", "approved_candidates")
# Ceilings for native lanes are the previously configured maxima; external
# review lanes can grow only after measured, successful work in their own turn.
LIMITS = {
    "training_steps": 24, "training_batch": 12, "weather": 3,
    "coordinate": 3, "open_data": 20, "learning_tasks": 5,
    "online_review": 4, "adaptive_review": 12, "self_update": 1,
    "intake": 6, "review": 32, "recheck": 8, "field": 4,
}
BASE = {**LIMITS, "intake": 3, "review": 8, "recheck": 5, "field": 2}
AMBER = {"training_steps": 8, "training_batch": 4, "weather": 1,
         "coordinate": 1, "open_data": 8, "learning_tasks": 2,
         "online_review": 2, "adaptive_review": 4, "self_update": 0,
         "intake": 1, "review": 4, "recheck": 2, "field": 1}
HOLD = dict.fromkeys(LIMITS, 0)

def valid_snapshot(p, sha):
    if not isinstance(p, dict) or set(p) != {"ok", "contract", "sha", "snapshot"}:
        return False
    if p["ok"] is not True or p["contract"] != CONTRACT or p["sha"] != sha:
        return False
    s = p["snapshot"]
    required = {*KEYS, "db_ms", "sample_limit"}
    return (isinstance(s, dict) and set(s) in (required, required | {"held_geo"})
            and s["sample_limit"] == SAMPLE
            and all(type(s[k]) is int and 0 <= s[k] <= SAMPLE for k in KEYS)
            and type(s.get("held_geo", 0)) is int
            and 0 <= s.get("held_geo", 0) <= s["public_candidates"]
            and sum(s[k] for k in KEYS[:4]) <= SAMPLE
            and s["public_candidates"] + s["approved_candidates"] <= SAMPLE
            and type(s["db_ms"]) in (int, float) and 0 <= s["db_ms"] <= 30000
            and math.isfinite(s["db_ms"]))

def intake_backlog(s):
    """Only an explicitly held manual batch may be excluded from intake routing.

    Keep all staged jobs in the capacity budget. Legacy
    snapshots have no exclusion and retain the original conservative behavior.
    """
    return s["public_candidates"] - s.get("held_geo", 0) + s["gap_staged"]

def read_snapshot(connect, *, sha, enabled):
    def hold():
        return {"ok": False, "contract": CONTRACT, "sha": sha, "status": "HOLD_CAPACITY_PROBE"}
    if not enabled():
        return hold()
    start = time.monotonic()
    c = None
    try:
        c = connect()
        if c.backend != "postgres":
            return hold()
        c.execute("SET TRANSACTION READ ONLY")
        c.execute("SET LOCAL statement_timeout = '2500ms'")
        c.execute("SET LOCAL lock_timeout = '1000ms'")
        jobs = c.execute("""WITH recent AS MATERIALIZED (
                SELECT status, question FROM public.knowledge_update_jobs ORDER BY id DESC LIMIT 128
            ) SELECT
              count(*) FILTER (WHERE status='GAP_REVIEW_PENDING') AS gap_pending,
              count(*) FILTER (WHERE status='GAP_CANDIDATE_STAGED') AS gap_staged,
              count(*) FILTER (WHERE status='GAP_RETEST_PENDING') AS gap_retest,
              count(*) FILTER (WHERE status='GAP_RECHECK_FAILED') AS gap_failed
              FROM recent WHERE left(question,14)='[HDVIA_GAP_V1|'""").fetchone()
        candidates = c.execute("""WITH recent AS MATERIALIZED (
                SELECT status, job_id, payload_json FROM public.knowledge_candidates ORDER BY id DESC LIMIT 128
            ), parsed AS MATERIALIZED (
                SELECT status, payload_json IS JSON OBJECT WITH UNIQUE KEYS AS unique_keys,
                    CASE WHEN payload_json IS JSON OBJECT
                    THEN payload_json::jsonb END AS p
                FROM recent WHERE job_id IS NULL
            ) SELECT count(*) FILTER (WHERE status='CANDIDATE') AS public_candidates,
                     count(*) FILTER (WHERE status='APPROVED') AS approved_candidates,
                     count(*) FILTER (WHERE status='CANDIDATE' AND unique_keys
                       AND p @> '{"origin":"van_manual_review","review_only":true,
                                "manual_review_required":true,"publication_authorized":false,
                                "execution_authorized":false,"import_authorized":false,
                                "verified":false,"rights_status":"PENDING_REVIEW",
                                "publication_status":"REVIEW_REQUIRED"}'::jsonb
                       AND ((p->>'intake_batch'='van-20261227-l05'
                             AND p->>'candidate_id' ~ '^candidate:van:20261227:l05-[0-9]{6}$')
                         OR (p->>'intake_batch'='van-20261227-l06'
                             AND p->>'candidate_id' ~ '^candidate:van:20261227:l06-[0-9]{6}$'))
                     ) AS held_geo
              FROM parsed WHERE p->>'origin' IN ('national_practice', 'van_manual_review')""").fetchone()
        snapshot = {k: int(jobs[k]) for k in KEYS[:4]}
        snapshot.update({k: int(candidates[k]) for k in KEYS[4:]})
        snapshot["held_geo"] = int(candidates["held_geo"])
        snapshot.update(db_ms=round((time.monotonic()-start)*1000, 2), sample_limit=SAMPLE)
        p = {"ok": True, "contract": CONTRACT, "sha": sha, "snapshot": snapshot}
        return p if enabled() and valid_snapshot(p, sha) else hold()
    except Exception:
        return hold()
    finally:
        if c is not None:
            try:
                c.rollback()
            finally:
                c.close()

def make_plan(p, sha, run_id, *, elapsed, now=None):
    now = int(time.time() if now is None else now)
    elapsed = round(elapsed,3) if math.isfinite(elapsed) and elapsed >= 0 else float("inf")
    valid = valid_snapshot(p, sha)
    s = p["snapshot"] if valid else None
    if not valid or not math.isfinite(elapsed) or elapsed < 0 or elapsed > 12 or s["db_ms"] > 3000:
        pressure, reason, caps = "HOLD", "PROBE_UNAVAILABLE_OR_SLOW", HOLD.copy()
    elif elapsed > 6 or s["db_ms"] > 1500:
        pressure, reason, caps = "AMBER", "SLOW_PROBE", AMBER.copy()
    else:
        pressure, reason, caps = "GREEN", "BOUNDED_HEALTHY_PROBE", LIMITS.copy()
        # Only explicit review-only geographic batches are ineligible for
        # this queue. Keep raw counts in the signed-off sample for auditing.
        queue = max(intake_backlog(s), s["gap_retest"])
        if queue >= 16:
            reason = "DOWNSTREAM_BACKLOG_SAMPLE"
            caps.update(training_steps=12, training_batch=8, intake=1)
        elif queue >= 8:
            reason = "DOWNSTREAM_BACKLOG_SAMPLE"
            caps.update(training_steps=18, training_batch=10, intake=3)
    return {"contract": CONTRACT, "sha": sha, "run_id": run_id, "created_at": now,
            "expires_at": now+TTL, "pressure": pressure, "reason": reason,
            "snapshot": s, "caps": caps,
            "probe_seconds": round(elapsed, 3) if math.isfinite(elapsed) and elapsed >= 0 else None}

def valid_capacity_plan(p, sha, run_id, *, now=None):
    now = time.time() if now is None else now
    if not isinstance(p, dict) or set(p) != {"contract","sha","run_id","created_at","expires_at",
                                             "pressure","reason","snapshot","caps","probe_seconds"}:
        return False
    if (not SHA_RE.fullmatch(sha) or p["sha"] != sha or p["contract"] != CONTRACT
        or type(p["run_id"]) is not int or p["run_id"] != run_id
        or type(p["created_at"]) is not int or type(p["expires_at"]) is not int
        or not p["created_at"] <= now <= p["expires_at"] or p["expires_at"]-p["created_at"] != TTL):
        return False
    if not isinstance(p["caps"],dict) or set(p["caps"]) != set(LIMITS) or any(type(v) is not int for v in p["caps"].values()):
        return False
    try:
        elapsed = p["probe_seconds"] if p["probe_seconds"] is not None else float("inf")
        expected = make_plan({"ok": True, "contract": CONTRACT, "sha": sha,
                              "snapshot": p["snapshot"]}, sha, run_id,
                             elapsed=elapsed, now=p["created_at"])
        return p == expected
    except (TypeError, ValueError, KeyError, OverflowError):
        return False
