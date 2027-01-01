"""Collect the production Self-QA counts on one release and one public view."""
import json
import os
from pathlib import Path
import re
import subprocess
from time import monotonic

import online_review_metrics as metrics
import online_gap_review as gaps
from online_catalog_review import COUNTERS, MAX_CASES, TOTAL, identity, valid_page
from production_version_gate import verify
from workflow_resilience import call_json


def run(sha, call, *, check=verify):
    if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid checkout")
    deadline = monotonic() + 210
    check(sha, require_learning=True)
    totals = dict.fromkeys(COUNTERS, 0)
    snapshot = None
    details = metrics.empty()
    detailed = reviewed = None
    priorities = gaps.empty()
    for offset in range(0, TOTAL, MAX_CASES):
        if monotonic() >= deadline:
            raise TimeoutError("Catalog review budget exhausted")
        page = call({"mode": "catalog_review", "expected_sha": sha, "offset": offset,
                     "limit": MAX_CASES, "snapshot": snapshot})
        if not valid_page(page, sha, offset, snapshot):
            raise ValueError("Incomplete or inconsistent production review")
        if detailed is None:
            detailed = "diagnostics" in page
            reviewed = "gap_review" in page
        if detailed != ("diagnostics" in page) or reviewed != ("gap_review" in page):
            raise ValueError("Mixed catalog diagnostics versions")
        if detailed:
            for key in metrics.SCHEMA:
                details[key] += page["diagnostics"][key]
        if reviewed:
            for key in gaps.FIELDS:
                priorities[key] += page["gap_review"][key]
        snapshot = page["snapshot_sha256"]
        for counter in COUNTERS:
            totals[counter] += page[counter]
    check(sha, require_learning=True)
    if (monotonic() >= deadline or totals["evaluated"] != TOTAL
            or not totals["ledger_reads"]):
        raise ValueError("Incomplete production coverage")
    report = identity(sha, 0, snapshot)
    del report["offset"]
    if detailed:
        if not metrics.valid(details, totals, 16000 * (TOTAL // MAX_CASES)):
            raise ValueError("Inconsistent aggregate catalog diagnostics")
        report["diagnostics"] = details
    if reviewed:
        if not gaps.valid(priorities, details, TOTAL // MAX_CASES):
            raise ValueError("Inconsistent aggregate gap review")
        report["gap_review"] = priorities
    return {**report, "status": "LIVE_CATALOG_REVIEW_COMPLETE",
            "scope": "LIVE_ENGINE_DIAGNOSTIC_ONLY", **totals}


def main():
    from campaign_rollover_worker import token
    sha = os.environ["GITHUB_SHA"]
    if (os.getenv("GITHUB_REF") != "refs/heads/main"
            or os.getenv("GITHUB_RUN_ATTEMPT") != "1" or os.getenv("HDVIA_AUTOMATION_STOP") != "0"
            or os.getenv("GITHUB_RUN_ATTEMPT") != "1"
            or os.getenv("HDVIA_AUTOMATION_STOP") != "0"
            or os.getenv("GITHUB_REPOSITORY") != "thanhhaitk01/hdvia"
            or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != sha):
        raise ValueError("Invalid review context")
    dest = Path("qa-results/live-selfqa.json")
    dest.parent.mkdir(exist_ok=True)
    dest.unlink(missing_ok=True)

    def remote(body):
        result = call_json("https://hdvia.vn", token(), "/api/v1/self-update/run",
                           body, timeout=25, retries=0)
        if not result["ok"]:
            print("LIVE_SELFQA_HOLD", body["offset"], result.get("http_status"))
            raise RuntimeError("Cannot confirm production response")
        return result["response"]

    report = run(sha, remote)
    wire = json.dumps(report, sort_keys=True)
    dest.write_text(wire + "\n", encoding="utf-8")
    print("LIVE_SELFQA_REVIEW", wire)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never log response bodies, headers, questions, prompts, or the token.
        print("HOLD_LIVE_SELFQA_RECONCILIATION", type(exc).__name__)
        raise SystemExit(1)
