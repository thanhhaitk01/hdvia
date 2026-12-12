"""QA-only import of reviewed candidate pointers. Never a publication or retest."""
import json
import os
import tempfile
from pathlib import Path
from collections import Counter
from urllib.parse import urlsplit

from selfqa_research_queue import digest, json_bytes, require
from selfqa_feedback_loop import offline
from research_evidence_ledger import ResearchEvidenceLedger
from research_completion_ledger import ResearchCompletionLedger
from research_result_evaluator import ResearchResultEvaluator
from knowledge_promotion_engine import KnowledgePromotionEngine
from knowledge_claims import requires_curator_review

def merge_review_pointers(row):
    """Retain the original review metadata; never manufacture source proof."""
    sources = {}
    for stage in ("previous_sources", "rechecked_sources"):
        for src in row.get(stage, []):
            url = src["url"]
            parsed = urlsplit(url)
            require(parsed.scheme == "https" and parsed.hostname and not parsed.username,
                    "Invalid review pointer")
            pointer = sources.setdefault(url, {"url": url, "observations": []})
            pointer["observations"].append({
                "stage": stage, "publisher": src.get("publisher"),
                "access": src.get("access"), "support_locator": src.get("support"),
            })
    for pointer in sources.values():
        history = pointer["observations"]
        publishers = list(dict.fromkeys(v["publisher"] for v in history if v["publisher"]))
        access = list(dict.fromkeys(v["access"] for v in history if v["access"]))
        pointer["publisher"] = publishers[0] if len(publishers) == 1 else None
        pointer["access"] = access[0] if len(access) == 1 else "HOLD_ACCESS_REVIEW"
        pointer["support_locators"] = list(dict.fromkeys(
            v["support_locator"] for v in history if v["support_locator"]))
        pointer["metadata_conflict"] = len(publishers) > 1 or len(access) > 1
        pointer["evidence_status"] = "UNVERIFIED_POINTER"
        pointer["publication_approved"] = False
    return sources

def run():
    raw = Path("qa-results/selfqa-handoff.json").read_bytes()
    identity = json.loads(Path("qa-results/selfqa-runtime-identity.json").read_bytes())
    handoff = json.loads(raw)
    target = os.environ["SELFQA_TARGET_SHA"]
    require(digest(raw) == os.environ["HANDOFF_SHA"] == identity["handoff_sha256"],
            "Handoff digest mismatch")
    require(handoff["target_sha"] == handoff["checkout_sha"] == identity["target_sha"] == target,
            "Target mismatch")
    fixture_raw = Path("qa/fixtures/selfqa_candidate_review_2026_12_11.json").read_bytes()
    fixture = json.loads(fixture_raw)
    require(fixture["policy"] == "MANUAL_CLAIM_TRIAGE_ONLY" and
            fixture["verified"] == fixture["published"] == fixture["retested"] == 0 and
            fixture["publication_approved"] is False, "Review fixture must remain held")
    plans = {p["task_id"]: p for p in handoff["research_plans"]}
    matches = {r["task_id"]:r for r in identity["tasks"]}
    claims = fixture["claims"]
    require(len(claims) == 16 and len({r["task_id"] for r in claims}) == 11 and
            len({(r["task_id"],r["claim_index"]) for r in claims}) == 16, "Invalid review inventory")
    require(Counter(r["status"] for r in claims) ==
            {"PRIORITY_CURATOR_REVIEW":3,"HOLD_EVIDENCE_OR_SCOPE":13}, "Unexpected review states")
    results = []
    pointer_review = []
    with offline(), tempfile.TemporaryDirectory(prefix="hdvia-review-only-") as tmp:
        root = Path(tmp)
        ledger = ResearchEvidenceLedger(root)
        completion = ResearchCompletionLedger(root)
        promoter = KnowledgePromotionEngine(root)
        for row in claims:
            require(row["publication_approved"] is False and
                    row["independent_families_confirmed"] is False and
                    row["execution_status"] == "WAIT_APPROVED_EXECUTOR", "Unapproved claim")
            task_id = row["task_id"]
            plan, match = plans.get(task_id), matches.get(task_id)
            # Never import stale tasks or assign a mismatched identity.
            if not plan or not match or match["status"] != "RUNTIME_ID_MATCH_SCOPE_REVIEW_REQUIRED":
                results.append({"task_id":task_id,"claim_index":row["claim_index"],"status":"HOLD_CURRENT_HANDOFF_MISMATCH"})
                continue
            require(plan["question_id"] == row["question_id"] == match["question_id"] and
                    match["candidate_entity_id"] == row["entity_id_candidate"] and
                    len(match["recognized_entities"]) == 1 and
                    match["recognized_entities"][0]["entity_id"] == row["entity_id_candidate"] and
                    plan["execution_status"] == "WAIT_APPROVED_EXECUTOR", "Identity mismatch")
            task = {**plan, "entity_id":row["entity_id_candidate"],
                    "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
            require(requires_curator_review(task), "Review hold missing")
            # Preserve source pointers with access quality. They are not verified
            # observations, and no source-family or numerical confidence is assigned.
            sources = merge_review_pointers(row)
            pointer_review.extend({"task_id": task_id, "question_id": row["question_id"],
                                   "claim_index": row["claim_index"], **pointer}
                                  for pointer in sources.values())
            observations = [{"source":"manual_review_pointer","source_url":url,
                "accessed_at":fixture["review_date"],"attribution":src.get("publisher"),
                "value":{"title":row["status"],"description":row["claim"],"snippet":row["scope"],
                         "label":src["access"],"url":url}} for url,src in sources.items()]
            require(observations, "Missing review pointers")
            first = ledger.record(task, observations, status="CANDIDATE_REVIEW")
            second = ResearchEvidenceLedger(root).record(task, observations, status="CANDIDATE_REVIEW")
            require(first["written"] == len(observations) and second["written"] == 0 and
                    second["skipped_existing"] == len(observations), "Review replay not idempotent")
            # A manual candidate remains OPEN, not a completed research result.
            evidence = {"status":"UNVERIFIED","confidence":0.0}
            decision = ResearchResultEvaluator().evaluate(task,evidence,[{"question":plan["question"]}])
            state = completion.mark(task,decision,evidence)
            require(state["status"] == "OPEN" and not completion.is_completed(task), "Candidate closed early")
            blocked = promoter.promote(task,evidence)
            require(not blocked["promoted"], "Unverified publication")
            # Exercise the publication hold independently of evidence status:
            # no verified observation is manufactured or persisted.
            hold = promoter.promote(task,{"status":"VERIFIED"})
            require(not hold["promoted"] and hold["reason"] == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW",
                    "Curator hold bypass")
            results.append({"task_id":task_id,"question_id":row["question_id"],
                            "claim_index":row["claim_index"],"entity_id":task["entity_id"],
                            "status":"SANDBOX_CANDIDATE_STORED","review_status":row["status"],
                            "pointers_written":first["written"],"replay_skipped":second["skipped_existing"],
                            "scope":row["scope"],"completion_status":state["status"],
                            "publication_status":"NOT_PUBLISHED"})
        stored = [json.loads(line) for line in ledger.path.read_text().splitlines()] if ledger.path.exists() else []
        require(len(stored) == sum(r.get("pointers_written",0) for r in results), "Candidate reload mismatch")
        require(len({r["evidence_id"] for r in stored}) == len(stored) and
                all(r["publication_status"]=="NOT_PUBLISHED" and r["evidence_status"]=="CANDIDATE_REVIEW"
                    and r["confidence"] is None and r["source_family"] is None for r in stored),
                "Invalid candidate reload")
        require(not promoter.path.exists(), "Validated ledger was created")
        Path("qa-results/selfqa-manual-candidate-ledger.jsonl").write_text(
            "".join(json.dumps(r,ensure_ascii=False)+"\n" for r in stored),encoding="utf-8")
    require(len(pointer_review) == len(stored), "Pointer review inventory mismatch")
    sidecar = {"policy": "QA_UNVERIFIED_SOURCE_POINTER_METADATA",
               "target_sha": target, "handoff_sha256": digest(raw),
               "fixture_sha256": digest(fixture_raw), "pointers": pointer_review,
               "verified": 0, "published": 0, "retested": 0}
    Path("qa-results/selfqa-manual-pointer-review.json").write_bytes(json_bytes(sidecar))
    report = {"policy":"SELFQA_MANUAL_CANDIDATE_SANDBOX_ONLY","target_sha":target,
              "handoff_sha256":digest(raw),"fixture_sha256":digest(fixture_raw),
              "counts":dict(Counter(r["status"] for r in results)),
              "pointer_count":len(stored),"results":results,"external_calls":0,
              "pointer_review_sha256":digest(json_bytes(sidecar)),
              "metadata_conflicts":sum(p["metadata_conflict"] for p in pointer_review),
              "missing_publishers":sum(not p["publisher"] for p in pointer_review),
              "verified":0,"published":0,"retested":0,"formal_acceptance":"LOCKED"}
    Path("qa-results/selfqa-manual-candidate-import.json").write_bytes(json_bytes(report))
    print("SELFQA_MANUAL_CANDIDATE_IMPORT "+json.dumps({k:v for k,v in report.items() if k!="results"}))

if __name__ == "__main__":
    run()
