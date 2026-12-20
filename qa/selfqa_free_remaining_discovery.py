"""One bounded continuation of the approved Wikimedia discovery batch."""
import json
import os
from pathlib import Path
from provider_budget import provider_budget, remaining
from qa.selfqa_free_reference_batch import plan, execute, TOPICS
from qa.selfqa_free_metadata_review import RECEIPT, groups
from selfqa_research_queue import digest, require, json_bytes

CAP = 24


def query_key(task):
    return (task["subject"], task["source"], TOPICS[task["domain"]])


def pending_groups(review, snapshot):
    groups(snapshot)  # Validate the original retained batch provenance.
    done = {query_key(row) for row in snapshot["receipt"]["results"]}
    unique = {}
    for task in plan(review):
        key = query_key(task)
        if key in done:
            continue
        row = unique.setdefault(key, {**task, "linked_groups": []})
        row["linked_groups"].append({"domain":task["domain"], "case_ids":task["case_ids"]})
        row["case_ids"] = sorted(set(row["case_ids"] + task["case_ids"]))
    return list(unique.values())


def run(review, snapshot, *, executor=execute):
    pending = pending_groups(review, snapshot)
    results = []
    attempted = 0
    stopped = None
    with provider_budget(180):
        for task in pending[:CAP]:
            if remaining() < 1:
                stopped = "TIME_BUDGET_EXHAUSTED"
                break
            report = executor([task])
            require(report["attempted_calls"] == 1 and len(report["results"]) == 1
                    and report["verified"] == report["published"] == report["score_delta"] == 0,
                    "Invalid reference result")
            result = report["results"][0]
            require(result["verified"] is False and result["published"] is False
                    and query_key(result) == query_key(task), "Reference result mismatch")
            results.append({**result,"linked_groups":task["linked_groups"]})
            attempted += 1
            if report.get("stopped") or result.get("http_status") != 200:
                stopped = report.get("stopped") or "PROVIDER_UNAVAILABLE"
                break
    return {"policy":"FREE_WIKIMEDIA_REMAINING_DISCOVERY_V1","max_calls":CAP,
            "unique_pending_queries":len(pending),"attempted_calls":attempted,
            "deferred_queries":len(pending)-attempted,
            "groups_with_leads":sum(len(row["linked_groups"]) for row in results if row["leads"]),
            "leads":sum(len(row["leads"]) for row in results),"results":results,
            "stopped":stopped,"verified":0,"published":0,"score_delta":0}


def main():
    require(os.getenv("HDVIA_AUTOMATION_STOP","0") == "0","Paused")
    root = Path("qa-results")
    raw = (root/"selfqa-cross-engine-source-review.json").read_bytes()
    review = json.loads(raw)
    target = os.environ["SELFQA_TARGET_SHA"]
    require(review["target_sha"] == target
            and review["handoff_sha256"] == digest((root/"selfqa-handoff.json").read_bytes())
            and review["report_sha256"] == digest(Path("data/self_qa/latest_report.json").read_bytes())
            and review["verified"] == review["published"] == 0
            and review["failed"] == len(review["rows"]) == len({r["case_id"] for r in review["rows"]}),
            "Unsealed review")
    prior = RECEIPT.read_bytes()
    report = run(review,json.loads(prior))
    report.update(target_sha=target,review_sha256=digest(raw),prior_sha256=digest(prior))
    (root/"selfqa-free-remaining-discovery.json").write_bytes(json_bytes(report))
    print("SELFQA_FREE_REMAINING_DISCOVERY "+json.dumps(
        {k:v for k,v in report.items() if k != "results"},ensure_ascii=False))
    print("SELFQA_FREE_REMAINING_RESULTS "+json.dumps(report["results"],ensure_ascii=False))


if __name__ == "__main__":
    main()
