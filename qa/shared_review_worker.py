"""Run one bounded review using only the self-update workflow's short-lived identity."""
import json
import os
from pathlib import Path
import subprocess
import time

from campaign_rollover_worker import CAPACITY_PATH, REPO, token
from capacity_control import make_plan, valid_capacity_plan, valid_snapshot
from production_version_gate import verify
from workflow_resilience import call_json

PIDS = {"01", "02", "03", "04", "05", "06", "22"}
COUNTS = {"count", "gaps", "queued", "claims_checked", "source_leads",
          "duplicates", "images_matched", "stale", "development_checked",
          "warehouse_scanned", "warehouse_held", "warehouse_duplicates",
          "warehouse_ready_for_review", "warehouse_queued", "warehouse_rechecked",
          "warehouse_traceable", "warehouse_unlinked", "warehouse_geo_held"}
RECORDED = "SHARED_REVIEW_RECORDED"
REPLAY = "SHARED_REVIEW_ALREADY_RECORDED"


def valid_review(p, sha, limit):
    fields = {"status", "ok", "sha", "slot", "processes", "review_only",
              "publication_authorized", "external_calls"} | COUNTS
    if (not isinstance(p, dict) or set(p) != fields or p["ok"] is not True
            or p["sha"] != sha or p["status"] not in (RECORDED, REPLAY)
            or p["review_only"] is not True or p["publication_authorized"] is not False
            or type(p["external_calls"]) is not int or p["external_calls"] != 0
            or not isinstance(p["processes"],dict) or set(p["processes"]) != PIDS
            or type(p["slot"]) is not int or abs(p["slot"] - int(time.time())//3600) > 1
            or not all(type(n) is int and n >= 0 for n in
                       [*(p[k] for k in COUNTS), *p["processes"].values()])):
        return False
    if p["status"] == REPLAY:
        return not any(p[k] for k in COUNTS) and not any(p["processes"].values())
    counts = p["processes"]
    return (1 <= p["count"] <= limit <= 3 and p["queued"] <= p["count"]
            and 1 <= p["claims_checked"] <= limit * 4
            and p["development_checked"] <= min(3, p["claims_checked"])
            and p["warehouse_geo_held"] <= (16 if limit == 3 else 4)
            and p["warehouse_scanned"] + p["warehouse_geo_held"] <= (1024 if limit == 3 else 128)
            and p["warehouse_scanned"] == (p["warehouse_held"] + p["warehouse_duplicates"]
                                             + p["warehouse_ready_for_review"])
            and p["warehouse_queued"] <= min(p["warehouse_ready_for_review"], 32 if limit == 3 else 4)
            and p["warehouse_traceable"] <= p["warehouse_rechecked"] <= limit - p["warehouse_unlinked"]
            and counts["03"] == counts["04"] == counts["06"] == p["claims_checked"]
            and counts["01"] == counts["22"] > 0 and counts["05"] == p["count"])


def request(sha, body, validator):
    verify(sha, require_learning=True)
    r = call_json("https://hdvia.vn", token(), "/api/v1/self-update/run",
                  {**body, "expected_sha": sha}, timeout=30, retries=0, validate=validator)
    if r.get("ok") is not True:
        raise RuntimeError("HOLD_REMOTE_RECONCILIATION")
    verify(sha, require_learning=True)
    return r["response"]


def main():
    sha = os.environ["GITHUB_SHA"]
    run_id = int(os.environ["GITHUB_RUN_ID"])
    if (os.getenv("GITHUB_REF") != "refs/heads/main" or os.getenv("GITHUB_REPOSITORY") != REPO
            or os.getenv("GITHUB_RUN_ATTEMPT") != "1" or os.getenv("HDVIA_AUTOMATION_STOP") != "0"
            or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != sha):
        raise ValueError("HOLD_WORKFLOW")
    if os.getenv("FROM_CAMPAIGN") == "true":
        budget = json.loads(CAPACITY_PATH.read_text())
    else:
        started = time.monotonic()
        sample = request(sha, {"mode":"capacity_snapshot"}, lambda x:valid_snapshot(x,sha))
        budget = make_plan(sample, sha, run_id, elapsed=time.monotonic()-started)
    if not valid_capacity_plan(budget, sha, run_id):
        raise ValueError("HOLD_CAPACITY_MISMATCH")
    if budget["pressure"] == "HOLD":
        print("HOLD_CAPACITY_PROBE",sha)
        return
    limit = min(3, budget["caps"]["intake"])
    body = {"mode": "shared_review", "limit": limit}
    if os.getenv("FROM_CAMPAIGN") == "true" and budget["pressure"] == "GREEN":
        from campaign_rollover_worker import STATE_PATH
        from event_relay import load_checkpoint
        from development_review_queue import development_targets
        targets = development_targets(load_checkpoint(STATE_PATH), sha, run_id, int(time.time()) // 3600)
        if targets:
            body["development_targets"] = targets
    response = request(sha, body,
                       lambda x:valid_review(x,sha,limit))
    print("HDVIA_SHARED_REVIEW", json.dumps(response, separators=(",",":")))
    output = Path("qa-results/shared-review.json")
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(response))
    if budget["pressure"] == "GREEN":
        with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
            print("catalog_ready=true", file=stream)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("HOLD_SHARED_REVIEW_RECONCILIATION", type(exc).__name__)
        raise SystemExit(1)
