"""Bounded event relay. No database credentials, OIDC, publication or code writes."""
import datetime as dt
import gzip
import json
import os
from pathlib import Path
import subprocess
import time

from campaign_rollover_worker import (
    REPO, CAP_BYTES, MAX_WIRE, validate_state, gh, STATE_PATH, RECEIPTS_PATH, CAPACITY_PATH,
)
from campaign_rollover import valid_step
from capacity_control import intake_backlog, valid_capacity_plan
from development_review_queue import review_summary
from production_version_gate import verify

WORKFLOW = "hdvia-self-update.yml"
INTAKE = "hdvia-continuous-knowledge-media.yml"
MAX_STARTS_PER_UTC_DAY = 96
# Four intake opportunities align with the four authorized curator slots.
MAX_INTAKE_STARTS_PER_UTC_DAY = 4
INTAKE_MIN_INTERVAL_SECONDS = 3 * 60 * 60
OUT = STATE_PATH.parent / "event-handoff.json"


def load_json(path, limit=MAX_WIRE):
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("oversize relay input")
    return json.loads(data)


def load_checkpoint(path):
    if path.stat().st_size > MAX_WIRE:
        raise ValueError("oversize checkpoint")
    with gzip.open(path, "rb") as f:
        raw = f.read(CAP_BYTES + 1)
    if len(raw) > CAP_BYTES:
        raise ValueError("oversize checkpoint")
    return validate_state(json.loads(raw))


def decide(s, plan, receipts, sha, run_id, *, now=None):
    """Only validated bounded receipts and a fresh capacity plan can signal work."""
    validate_state(s)
    if s["last_run"] != run_id or not valid_capacity_plan(plan, sha, run_id, now=now):
        raise ValueError("stale run or capacity")
    out = {"contract": "HDVIA_EVENT_HANDOFF_V1", "sha": sha, "run_id": run_id,
           "status": s["status"], "pressure": plan["pressure"],
           "stage": s["stage"], "stage_progress": s["stage_progress"], "distinct": s["total"],
           "actions": {}, "evaluated": 0, "new_countable": 0, "snapshot": plan["snapshot"],
           "publication_authorized": False, "model_weights_updated": False}
    if plan["pressure"] == "HOLD" or s["scope_sha"] != sha:
        return out
    if not isinstance(receipts, list) or len(receipts) > plan["caps"]["training_steps"]:
        raise ValueError("invalid receipts")
    seen = set()
    for env in receipts:
        r = {"ok": True, **env["receipt"]}
        ids = [c["case_id"] for c in r["cases"]]
        if (env.get("ok") is not True or env.get("status") != "SUCCESS"
            or env.get("http_status") != 200 or len(ids) > plan["caps"]["training_batch"]
            or not valid_step(r, sha, s["snapshot"], ids) or seen.intersection(ids)
            or type(env.get("new_countable")) is not int
            or not 0 <= env["new_countable"] <= sum(c["countable"] for c in r["cases"])):
            raise ValueError("invalid or repeated receipt")
        seen.update(ids)
        out["evaluated"] += sum(c["countable"] for c in r["cases"])
        out["new_countable"] += env["new_countable"]
    if out["new_countable"] > s["total"]:
        raise ValueError("inconsistent checkpoint")
    sample, caps = plan["snapshot"], plan["caps"]
    out["intake_backlog"] = intake_backlog(sample)
    out["development_review"] = review_summary(s, limit=8)
    # This is a routing signal, not approval to change lifecycle or publish.
    if sample["public_candidates"] or sample["gap_staged"]:
        out["actions"]["curator_review"] = {"status": "READY_FOR_AUTHORIZED_REVIEW",
                                            "cap": caps["review"]}
    if sample["gap_retest"]:
        out["actions"]["recheck"] = {"status": "READY_FOR_AUTHORIZED_RETEST",
                                      "cap": caps["recheck"]}
    if sample["gap_failed"]:
        out["actions"]["field"] = {"status": "READY_FOR_AUTHORIZED_FIELD_REVIEW",
                                    "cap": caps["field"]}
    if (sample["gap_pending"] and caps["intake"] and plan["pressure"] == "GREEN"
        and out["intake_backlog"] < 16
        and sample["gap_retest"] < 16
        and s["status"] in {"RESUME_NEXT_WATCHDOG", "HOLD_QUALITY_GATE_OR_NEW_EVIDENCE",
                            "HOLD_WAITING_FOR_NEW_APPROVED_CASES"}):
        out["actions"]["intake"] = {"status": "READY", "cap": caps["intake"]}
    if (s["status"] == "RESUME_NEXT_WATCHDOG" and out["evaluated"] > 0 and s["cursor"] > 0
        and s["hold_until"] <= (time.time() if now is None else now)):
        out["actions"]["training"] = {"status": "READY", "cap": caps["training_steps"]}
    return out


def admission(workflow, run_id, limit, *, today=None, now=None, read=gh):
    clock = dt.datetime.now(dt.timezone.utc) if now is None else now
    if clock.tzinfo is None or clock.utcoffset() is None:
        return "HOLD_ADMISSION_CLOCK"
    clock = clock.astimezone(dt.timezone.utc)
    day = today or clock.date().isoformat()
    base = f"repos/{REPO}/actions/workflows/{workflow}/runs?branch=main"
    recent = read(base + f"&created={day}&per_page=100")
    if (type(recent.get("total_count")) is not int or not 0 <= recent["total_count"] < limit
        or not isinstance(recent.get("workflow_runs"), list)):
        return "DAILY_LIMIT_OR_UNKNOWN"
    # Also check older unfinished runs, e.g. a run queued at midnight.
    listing = read(base + "&per_page=100")
    runs = listing["workflow_runs"]
    if not isinstance(runs, list):
        raise ValueError("invalid workflow list")
    if any(not isinstance(r, dict) or type(r.get("id")) is not int or not isinstance(r.get("status"), str) for r in runs):
        return "HOLD_ADMISSION_HISTORY"
    if any(r.get("id") != run_id and r.get("status") != "completed" for r in runs):
        return "OTHER_RUN_ACTIVE"
    if workflow == INTAKE:
        # Across UTC midnight as well: admission must not burst or guess when
        # the last candidate acquisition time is missing or inconsistent.
        if recent["total_count"] > len(runs):
            return "HOLD_ADMISSION_HISTORY"
        for row in runs:
            try:
                raw = row["created_at"]
                started = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if started.tzinfo is None or started.utcoffset() is None or started > clock:
                    raise ValueError("invalid run time")
            except (KeyError, AttributeError, TypeError, ValueError):
                return "HOLD_ADMISSION_HISTORY"
            if (clock - started).total_seconds() < INTAKE_MIN_INTERVAL_SECONDS:
                return "INTAKE_COOLDOWN"
    return "READY"


def dispatch(workflow, inputs, sha):
    if workflow not in (WORKFLOW, INTAKE) or inputs.get("expected_sha") != sha:
        raise ValueError("invalid dispatch target")
    verify(sha, require_learning=True)
    # Exactly one POST; an ambiguous timeout is not retried.
    subprocess.run(["gh", "api", "--method", "POST",
                    f"repos/{REPO}/actions/workflows/{workflow}/dispatches", "--input", "-"],
                   input=json.dumps({"ref": "main", "inputs": inputs}).encode(),
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=20)


def main():
    sha = os.environ["GITHUB_SHA"]
    run_id = int(os.environ["GITHUB_RUN_ID"])
    if (os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main"
        or os.environ.get("GITHUB_RUN_ATTEMPT") != "1"
        or os.environ.get("HDVIA_RELAY_STOP") != "0"
        or os.environ.get("HDVIA_RELAY_MODE") != "scheduled"):
        raise ValueError("relay disabled")
    verify(sha, require_learning=True)
    run = gh(f"repos/{REPO}/actions/runs/{run_id}")
    if (run.get("head_sha") != sha or run.get("head_branch") != "main"
        or run.get("path", "").split("@")[0] != ".github/workflows/" + WORKFLOW
        or run.get("run_attempt") != 1 or run.get("status") != "in_progress"
        or run.get("event") not in ("workflow_dispatch", "schedule")):
        raise ValueError("untrusted origin")
    jobs = gh(f"repos/{REPO}/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    if len([j for j in jobs if j.get("name") == "campaign" and j.get("status") == "completed"
            and j.get("conclusion") == "success"]) != 1:
        raise ValueError("campaign job not successful")
    out = decide(load_checkpoint(STATE_PATH), load_json(CAPACITY_PATH),
                 load_json(RECEIPTS_PATH), sha, run_id)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    def report():
        OUT.write_text(json.dumps(out, sort_keys=True, separators=(",", ":")))
        print(json.dumps(out, sort_keys=True), flush=True)
    report()
    for role, workflow, limit, enabled in (
        ("intake", INTAKE, MAX_INTAKE_STARTS_PER_UTC_DAY,
         os.environ.get("HDVIA_RELAY_LEARNING") == "scheduled"),
        ("training", WORKFLOW, MAX_STARTS_PER_UTC_DAY, True),
    ):
        action = out["actions"].get(role)
        if not action or not enabled:
            continue
        try:
            admission_status = admission(workflow, run_id, limit)
            action["status"] = admission_status
            if admission_status == "READY":
                # Persist intent before issuing a potentially ambiguous request.
                action["status"] = "DISPATCH_ATTEMPTED"
                report()
                inputs = {"expected_sha": sha}
                if role == "training":
                    inputs.update(lane="campaign", parent_run=str(run_id))
                dispatch(workflow, inputs, sha)
                action["status"] = "DISPATCH_ACCEPTED"
        except Exception:
            action["status"] = "HOLD_DISPATCH_UNCERTAIN"
            report()
            raise
        report()


if __name__ == "__main__":
    main()
