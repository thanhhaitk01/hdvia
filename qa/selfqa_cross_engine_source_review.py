"""Candidate-only cross-engine exercise on every actual failed Self-QA case.

Consumes the sealed report, not generated answers. Does not call providers,
inspect pixels, execute research, change scores, or authorize publication.
"""
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from selfqa_research_queue import build_handoff, digest, json_bytes, require
from selfqa_feedback_loop import offline

def exact_scope(question, subject):
    from knowledge_recognition import recognize
    rec = recognize(question)
    entities = rec.get("entities", [])
    if (len(entities) != 1 or rec.get("ambiguities") or rec.get("unresolved_specific")
            or entities[0].get("name") != subject or not entities[0].get("is_geographic")
            or entities[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    return entities[0].get("entity_id")

def attach_historical_pointers(failures, rows, fixture):
    """Bind manual source leads to exact current failed questions, never claims."""
    from urllib.parse import urlsplit
    require(fixture["policy"] == "HISTORICAL_RESEARCH_POINTERS_ONLY"
            and fixture["publication_authorized"] is False, "Invalid pointer policy")
    by_case = {row["case_id"]: row for row in rows}
    index = {(r["entity_name"], r["expected_domain"], r["query"]):
             digest(json.dumps([r["entity_name"], r["expected_domain"], r["query"]], ensure_ascii=False).encode())
             for r in failures}
    seen = set()
    attached = []
    for entry in fixture["entries"]:
        key = (entry["subject"], entry["domain"], entry["question"])
        require(key not in seen and entry["domain"] == "HISTORY"
                and entry["verified"] is False and entry["publication_authorized"] is False,
                "Invalid or duplicate research pointer")
        seen.add(key)
        urls = entry["urls"]
        require(isinstance(urls, list) and urls and len(urls) == len(set(urls))
                and all(urlsplit(url).scheme == "https" and urlsplit(url).hostname
                        and not urlsplit(url).username for url in urls), "Invalid pointer URL")
        cid = index.get(key)
        row = by_case.get(cid)
        if not row or not row.get("entity_id") or row["lane"] != "STABLE_RESEARCH_REVIEW":
            continue
        require(row["subject"] == entry["subject"] and row["domain"] == "HISTORY", "Pointer scope mismatch")
        # An updated recognition result must not silently rebind old research
        # to a different geographic or historical subject.
        if entry.get("expected_entity_id") and entry["expected_entity_id"] != row["entity_id"]:
            continue
        attached.append({**entry, "case_id": cid, "task_id": row["task_id"], "entity_id": row["entity_id"],
                         "state": "HOLD_CURATOR_SCOPE_AND_ACCESS_REVIEW",
                         "read_authorized": False})
    return attached


def stage_historical_pointers(rows, review_date, root):
    """Exercise the existing candidate ledger without authorizing source reads."""
    from research_evidence_ledger import ResearchEvidenceLedger
    from source_policy_review import classify_reference
    ledger = ResearchEvidenceLedger(root)
    out = []
    for row in rows:
        require(row["verified"] is False and row["publication_authorized"] is False
                and row["read_authorized"] is False and row["entity_id"],
                "Historical pointer is not held")
        task = {"entity_id": row["entity_id"], "entity": row["subject"],
                "domain": row["domain"], "question": row["question"]}
        observations = []
        for url in row["urls"]:
            policy = classify_reference(url)
            require(policy["automatic_collection"] is False
                    and policy["publication_authorized"] is False,
                    "Unexpected source authority")
            observations.append({"source": "manual_review_pointer", "source_url": url,
                                 "accessed_at": review_date,
                                 "value": {"title": "HOLD_CURATOR_SCOPE_AND_ACCESS_REVIEW",
                                           "snippet": row["scope"],
                                           "label": policy["classification"],
                                           "url": url, "reference_only": True}})
        first = ledger.record(task, observations, status="CANDIDATE_REVIEW")
        second = ResearchEvidenceLedger(root).record(task, observations, status="CANDIDATE_REVIEW")
        require(first["written"] + first["skipped_existing"] == len(observations)
                and second["written"] == 0 and second["skipped_existing"] == len(observations),
                "Candidate replay mismatch")
        out.append({"case_id": row["case_id"], "entity_id": row["entity_id"],
                    "pointer_count": len(observations), "replay_skipped": second["skipped_existing"],
                    "verified": False, "publication_authorized": False})
    stored = [json.loads(line) for line in ledger.path.read_text().splitlines()] if ledger.path.exists() else []
    require(len({r["evidence_id"] for r in stored}) == len(stored)
            and all(r["evidence_status"] == "CANDIDATE_REVIEW"
                    and r["publication_status"] == "NOT_PUBLISHED"
                    and r["confidence"] is None and r["source_family"] is None for r in stored),
            "Invalid staged evidence")
    return out, stored


def stage_historical_fact_candidates(rows, review_date, root):
    """Carry manually reviewed facts, not only URLs, to the exact held case.
    Separate excerpt-only leads from source-text candidates; neither is approved.
    """
    from datetime import date
    from knowledge_claims import public_source_url
    from research_evidence_ledger import ResearchEvidenceLedger
    date.fromisoformat(review_date)
    ledger = ResearchEvidenceLedger(root)
    output = []
    seen = set()
    for row in rows:
        require(row.get("verified") is False and row.get("publication_authorized") is False
                and row.get("read_authorized") is False and row.get("entity_id"), "Candidate must remain held")
        for claim in row.get("fact_candidates", []):
            key = (row["case_id"], claim["claim_index"])
            require(key not in seen and claim.get("verified") is False
                    and claim.get("publication_authorized") is False
                    and claim["access"] in {"FULL_TEXT", "SEARCH_EXCERPT"}
                    and public_source_url(claim["source_url"])
                    and all(isinstance(claim.get(k), str) and 0 < len(claim[k]) <= 500
                            for k in ("fact", "period", "locator"))
                    and row.get("domain") == "HISTORY", "Invalid historical candidate")
            seen.add(key)
            task = {"entity_id": row["entity_id"], "entity": row["subject"],
                    "domain": "HISTORY", "question": row["question"]}
            obs = {"source":"manual_historical_fact_review", "source_url":claim["source_url"],
                   "accessed_at":review_date,
                   "value":{"title":claim["period"],"description":claim["fact"],
                            "snippet":row["scope"],"extract":claim["locator"],
                            "label":claim["access"],"reference_only":True}}
            first = ledger.record(task,[obs],status="CANDIDATE_REVIEW")
            replay = ledger.record(task,[obs],status="CANDIDATE_REVIEW")
            require(first["written"] + first["skipped_existing"] == 1
                    and replay["written"] == 0 and replay["skipped_existing"] == 1,
                    "Fact candidate replay mismatch")
            disposition = claim.get("review_disposition")
            actions = {
                "PRIORITY_SCOPE_REVIEW": ("HOLD_CURATOR_FACT_AND_SCOPE", "REVIEW_EXACT_SCOPE_AND_SOURCE"),
                "CHECK_EXISTING_REVIEWED_CLAIM": ("HOLD_EXISTING_CLAIM_COMPARISON", "CHECK_EXACT_APPROVED_ID_AND_SCOPE"),
                "HOLD_ORIGINAL_VISUAL_REVIEW": ("HOLD_ORIGINAL_VISUAL_REVIEW", "INSPECT_ORIGINAL_DOCUMENT"),
                "HOLD_FULL_TEXT_ACCESS": ("HOLD_FULL_TEXT_ACCESS", "OBTAIN_SOURCE_TEXT"),
            }
            require(disposition is None or disposition in actions, "Unknown review disposition")
            state, next_action = actions.get(disposition, ("HOLD_CURATOR_FACT_AND_SCOPE", "REVIEW_EXACT_SCOPE_AND_SOURCE"))
            if claim["access"] != "FULL_TEXT":
                state, next_action = "HOLD_FULL_TEXT_ACCESS", "OBTAIN_SOURCE_TEXT"
            output.append({**claim,"case_id":row["case_id"],"task_id":row["task_id"],
                           "entity_id":row["entity_id"],"subject":row["subject"],
                           "question":row["question"],"scope":row["scope"],
                           "state":state,"next_action":next_action,
                           "evidence_id":ledger._identity({
                               "entity_id":task["entity_id"],"entity":task["entity"],
                               "domain":task["domain"],"question":task["question"],
                               "source":obs["source"],"source_url":obs["source_url"],
                               "value_excerpt":ledger.compact_value(obs["value"])}),
                           "verified":False,"publication_authorized":False})
    stored = [json.loads(line) for line in ledger.path.read_text().splitlines()] if ledger.path.exists() else []
    require(len(stored)==len(output) and all(r["publication_status"]=="NOT_PUBLISHED"
            and r["evidence_status"]=="CANDIDATE_REVIEW" and r["confidence"] is None
            for r in stored),"Unexpected historical candidate state")
    require({r["evidence_id"] for r in output} == {r["evidence_id"] for r in stored},
            "Review packet does not match candidate ledger")
    return output,stored


def stage_food_review(failures, rows, fixture, root):
    """Bind article-body proposals to the exact sealed case, not a nearby entity.
    Source review is partial and does not grant ingestion/publication authority.
    """
    from datetime import date
    from knowledge_claims import public_source_url
    from research_evidence_ledger import ResearchEvidenceLedger
    require(fixture.get("policy")=="FOOD_REVIEW_PROPOSALS_ONLY"
            and fixture.get("publication_authorized") is False,"Invalid food review policy")
    date.fromisoformat(fixture["review_date"])
    cases={(f["entity_name"],f["expected_domain"],f["query"]):digest(json.dumps(
        [f["entity_name"],f["expected_domain"],f["query"]],ensure_ascii=False).encode()) for f in failures}
    by_id={r["case_id"]:r for r in rows}
    ledger=ResearchEvidenceLedger(root)
    seen=set();out=[]
    for entry in fixture["entries"]:
        key=(entry["subject"],entry["domain"],entry["question"])
        require(key not in seen and entry["domain"]=="FOOD"
                and entry.get("verified") is False and entry.get("publication_authorized") is False
                and entry.get("access")=="ARTICLE_BODY_REVIEWED"
                and public_source_url(entry["source_url"])
                and all(isinstance(entry.get(k),str) and 0<len(entry[k])<=500
                        for k in ("expected_entity_id","dish","fact","locator","support_scope","remaining_gap")),
                "Invalid food proposal")
        seen.add(key)
        cid=cases.get(key);row=by_id.get(cid)
        packet={**entry,"case_id":cid,"verified":False,"publication_authorized":False,
                "read_authorized":False,"full_question_supported":False}
        if (not row or row.get("entity_id")!=entry["expected_entity_id"]
                or row.get("domain")!="FOOD" or row.get("subject")!=entry["subject"]
                or row.get("lane")!="STABLE_RESEARCH_REVIEW"):
            out.append({**packet,"state":"HOLD_EXACT_CASE_OR_IDENTITY_MISMATCH"})
            continue
        task={"entity_id":row["entity_id"],"entity":entry["subject"],"domain":"FOOD",
              "question":entry["question"]}
        obs={"source":"manual_food_review_pointer","source_url":entry["source_url"],
             "accessed_at":fixture["review_date"],
             "value":{"title":entry["dish"],"description":entry["fact"],"extract":entry["locator"],
                      "label":entry["support_scope"],"snippet":entry["remaining_gap"],"reference_only":True}}
        first=ledger.record(task,[obs],status="CANDIDATE_REVIEW")
        replay=ledger.record(task,[obs],status="CANDIDATE_REVIEW")
        require(first["written"]+first["skipped_existing"]==1
                and replay["written"]==0 and replay["skipped_existing"]==1,"Food proposal replay mismatch")
        eid=ledger._identity({**task,"source":obs["source"],"source_url":obs["source_url"],
                              "value_excerpt":ledger.compact_value(obs["value"])})
        out.append({**packet,"entity_id":row["entity_id"],"task_id":row["task_id"],
                    "evidence_id":eid,"state":"HOLD_CURATOR_PARTIAL_FOOD_REVIEW"})
    stored=[json.loads(line) for line in ledger.path.read_text().splitlines()] if ledger.path.exists() else []
    require({r["evidence_id"] for r in out if r.get("evidence_id")}=={r["evidence_id"] for r in stored}
            and all(r["publication_status"]=="NOT_PUBLISHED" and r["evidence_status"]=="CANDIDATE_REVIEW"
                    for r in stored),"Food proposal ledger mismatch")
    return out,stored


def compare_retained_candidates(historical, food, approved_rows):
    """Read-only comparison against current publishable claims, not semantic proof.

    Exact text matches are review hints only. Different wording is not a
    contradiction, and a nearby dish or subject is never equivalent evidence.
    """
    from knowledge_claims import has_public_evidence
    from collections import defaultdict
    def norm(value):
        return " ".join(value.split()) if isinstance(value,str) else ""
    index=defaultdict(list)
    for row in approved_rows:
        if has_public_evidence(row):
            index[(row["entity_id"],row["topic_id"].split("/")[0])].append(row)
    result=[]
    for row,topic in [(r,"topic:09") for r in historical]+[(r,"topic:26") for r in food]:
        if not row.get("evidence_id"):
            continue
        require(row.get("verified") is False and row.get("publication_authorized") is False,
                "Unexpected approved candidate")
        candidates=index[(row["entity_id"],topic)]
        exact=[r["knowledge_id"] for r in candidates
               if norm(r.get("value"))==norm(row.get("fact")) and norm(row.get("fact"))
               and r.get("topic_id")==topic
               and not any(r.get(k) is not None for k in
                   ("related_entity_id","as_of","scope","valid_from","valid_to","unit","event_year"))]
        state=("EXACT_TEXT_REVIEW_HINT" if exact else "HOLD_COMPARE_SCOPE_AND_WORDING"
               if candidates else "HOLD_NO_CURRENT_APPROVED_SUBJECT_TOPIC")
        result.append({"case_id":row["case_id"],"evidence_id":row["evidence_id"],
                       "entity_id":row["entity_id"],"topic_id":topic,
                       "candidate_state":row["state"],"state":state,
                       "current_claim_ids":sorted({r["knowledge_id"] for r in candidates}),
                       "exact_text_claim_ids":sorted(set(exact)),
                       "verified":False,"publication_authorized":False,
                       "full_question_supported":False})
    return result


def review(report_raw, handoff_raw, media_raw, *, target, expected_handoff_sha):
    require(digest(handoff_raw) == expected_handoff_sha, "Handoff digest mismatch")
    handoff = json.loads(handoff_raw)
    report = json.loads(report_raw)
    require(handoff == build_handoff(report_raw, event_sha=handoff["event_sha"],
            checkout_sha=target, target_sha=target), "Handoff reconstruction mismatch")
    media = json.loads(media_raw)
    require(media["target_sha"] == target and media["handoff_sha256"] == digest(handoff_raw)
            and media["report_sha256"] == digest(report_raw)
            and media["verified"] == media["published"] == media["external_calls"] == 0
            and media["pixel_checks_performed"] == 0, "Media scope or authority mismatch")
    media_cases = {r["case_id"]: r for r in media["cases"]}
    require(len(media_cases) == len(media["cases"]) == handoff["lanes"].get(
            "HOLD_IMAGE_IDENTITY_VERIFICATION", 0), "Media inventory mismatch")
    cases = {r["case_id"]: r for r in handoff["cases"]}
    tasks = []
    matches = {}
    for failure in report["failures"]:
        subject, domain, question = (failure["entity_name"], failure["expected_domain"], failure["query"])
        cid = digest(json.dumps([subject, domain, question], ensure_ascii=False).encode())
        case = cases[cid]
        if case["lane"] == "HOLD_IMAGE_IDENTITY_VERIFICATION":
            require(cid in media_cases and media_cases[cid]["verified"] is False
                    and media_cases[cid]["publication_approved"] is False, "Media case not held")
        eid = exact_scope(question, subject)
        matches[cid] = eid
        tasks.append({"question_id": "selfqa:" + cid, "question": question, "entity": subject,
                      "entity_id": eid, "domain": domain, "publication_policy": "REVIEW_REQUIRED",
                      "curator_approved_for_publication": False})
    require(len(tasks) == len(cases) == handoff["failed"], "Incomplete case coverage")
    from research_brain import ResearchBrain
    from memory_brain import MemoryBrain
    from source_research_engine import SourceResearchEngine
    from source_auto_discovery_engine import SourceAutoDiscoveryEngine
    from source_expansion_engine import SourceExpansionEngine
    from source_registry import SOURCES, allowed_for_auto, free_reference_access
    from source_reference_catalog import reference_candidates
    from source_policy_review import classify_reference
    from open_data_reference_extract import reference_extract_status, reference_batch_status
    from source_independence_engine import SourceIndependenceEngine
    collector = SourceResearchEngine()
    manager = collector.connector_manager
    discovery = SourceAutoDiscoveryEngine(collector).discover()
    plans = ResearchBrain().plan(tasks, max_tasks=300) if tasks else []
    require(len(plans) == len(tasks), "Planner dropped a case")
    catalog = {r["reference_id"]: r for r in reference_candidates()}
    rows = []
    for plan in plans:
        cid = plan["question_id"].removeprefix("selfqa:")
        case = cases[cid]
        references = [catalog[rid] for rid in plan.get("reference_leads", []) if rid in catalog]
        require(len(references) == len(plan.get("reference_leads", [])), "Unresolvable reference")
        require(all(r["read_authorized"] is False and r["publication_authorized"] is False
                    for r in references), "Unsafe reference")
        # Registered/connected is not confirmation of free commercial use.
        connected = [s for s in plan["sources"] if s in SOURCES
                     and manager.can_collect(s) and allowed_for_auto(s)]
        families = {SourceIndependenceEngine().automatic_family(s) for s in connected} - {""}
        free_candidates = [source for source in connected
                           if free_reference_access(source) == "FREE_REFERENCE_CANDIDATE"]
        access_holds = {source: free_reference_access(source) for source in connected
                        if source not in free_candidates}
        policies = Counter(classify_reference(r["locator"])["classification"] for r in references)
        extracted = plan.get("open_data_reference_extract", [])
        require(all(r["publication_authorized"] is False and r["claim_verified"] is False
                    for r in extracted), "Unsafe extract")
        rows.append({"case_id": cid, "task_id": plan["task_id"], "subject": case["subject"],
                     "domain": case["domain"], "lane": case["lane"], "entity_id": matches[cid],
                     "connected_provider_candidates": connected, "candidate_source_families": len(families),
                     "free_reference_candidates": free_candidates, "source_access_holds": access_holds,
                     "free_reference_execution_authorized": False,
                     "reference_count": len(references), "reference_policy_counts": dict(policies),
                     "exact_extract_count": len(extracted),
                     "next_state": "HOLD_IDENTITY_REVIEW" if not matches[cid] else case["lane"],
                     "verified": False, "publication_authorized": False})
    require({r["case_id"] for r in rows} == set(cases), "Incomplete or duplicate case routing")
    with TemporaryDirectory(prefix="hdvia-cross-engine-") as temp:
        mem = MemoryBrain(Path(temp))
        # Isolated read-only queue: do not save claims or modify the report.
        require(mem.path == Path(temp) / "data/warehouse/autonomous_learning_memory.json", "Nonisolated memory")
        queue = mem.source_review_queue(plans, limit=500)
        require(all(r["read_authorized"] is False and r["publication_authorized"] is False
                    for r in queue["rows"]), "Unsafe queue")
    expansion = SourceExpansionEngine(SOURCES, manager).plan(sorted({r["domain"] for r in rows}))
    fixture_raw = Path("qa/fixtures/selfqa_historical_pointers_2026_12_12.json").read_bytes()
    fixture = json.loads(fixture_raw)
    historical = attach_historical_pointers(report["failures"], rows, fixture)
    with TemporaryDirectory(prefix="hdvia-historical-pointer-") as temp:
        staged, historical_ledger = stage_historical_pointers(historical, fixture["review_date"], Path(temp))
    with TemporaryDirectory(prefix="hdvia-historical-facts-") as temp:
        fact_candidates, fact_ledger = stage_historical_fact_candidates(
            historical, fixture.get("fact_review_date", fixture["review_date"]), Path(temp))
    food_raw=Path("qa/fixtures/selfqa_food_pointers_2026_12_12.json").read_bytes()
    with TemporaryDirectory(prefix="hdvia-food-review-") as temp:
        food_review,food_ledger=stage_food_review(report["failures"],rows,json.loads(food_raw),Path(temp))
    from knowledge_layer import load_typed_claims
    comparisons=compare_retained_candidates(fact_candidates,food_review,load_typed_claims())
    return {"policy": "SELFQA_CROSS_ENGINE_SOURCE_REVIEW_ONLY", "target_sha": target,
            "stable_candidate_comparison":comparisons,
            "stable_candidate_comparison_states":dict(Counter(r["state"] for r in comparisons)),
            "food_fixture_sha256":digest(food_raw),"food_proposals":len(food_review),
            "food_staged":len(food_ledger),"food_review_states":dict(Counter(r["state"] for r in food_review)),
            "food_review":food_review,"food_candidate_ledger":food_ledger,
            "report_sha256": digest(report_raw), "handoff_sha256": digest(handoff_raw),
            "media_review_sha256": digest(media_raw),
            "evaluated": handoff["evaluated"], "passed": handoff["passed"], "failed": handoff["failed"],
            "routed": len(rows), "lanes": dict(Counter(r["lane"] for r in rows)),
            "domain_counts": dict(Counter(r["domain"] for r in rows)),
            "exact_identity_cases": sum(bool(r["entity_id"]) for r in rows),
            "cases_with_reference_leads": sum(r["reference_count"] > 0 for r in rows),
            "cases_with_exact_extract": sum(r["exact_extract_count"] > 0 for r in rows),
            "cases_with_connected_provider_candidates": sum(bool(r["connected_provider_candidates"]) for r in rows),
            "free_reference_case_count": sum(bool(r["free_reference_candidates"]) for r in rows),
            "free_reference_sources": sorted({s for r in rows for s in r["free_reference_candidates"]}),
            "source_access_hold_counts": dict(Counter(reason for r in rows for reason in r["source_access_holds"].values())),
            "free_reference_policy": "REVIEW_BEFORE_LIVE_CALL; NO_PAID_API",
            "registered_sources": discovery["registered_sources"],
            "connected_sources": len(discovery["connected_sources"]),
            "discovery_reference_count": discovery["reference_candidate_count"],
            "expansion_reference_count": len(expansion["reference_candidates"]),
            "review_queue_pending": queue["pending"], "review_queue_selected": queue["selected"],
            "extract_status": reference_extract_status(), "batch_status": reference_batch_status(),
            "rows": rows, "review_queue": queue["rows"],
            "historical_pointer_fixture_sha256": digest(fixture_raw),
            "historical_pointer_cases": len(historical), "historical_pointer_reviews": historical,
            "historical_ledger_records": len(historical_ledger), "historical_staged_cases": len(staged),
            "historical_staging": staged, "historical_candidate_ledger": historical_ledger,
            "historical_fact_candidates": len(fact_candidates),
            "historical_fact_candidate_cases": len({r["case_id"] for r in fact_candidates}),
            "historical_fact_access_counts": dict(Counter(r["access"] for r in fact_candidates)),
            "historical_fact_review_states": dict(Counter(r["state"] for r in fact_candidates)),
            "historical_fact_review": fact_candidates, "historical_fact_ledger": fact_ledger,
            "additional_external_calls": 0, "executed_research": 0, "pixel_checks": 0,
            "verified": 0, "published": 0, "score_delta": 0, "formal_acceptance": "LOCKED"}

def main():
    root = Path("qa-results")
    with offline():
        output = review(Path("data/self_qa/latest_report.json").read_bytes(),
                        (root / "selfqa-handoff.json").read_bytes(),
                        (root / "selfqa-media-gap-review.json").read_bytes(),
                        target=os.environ["SELFQA_TARGET_SHA"],
                        expected_handoff_sha=os.environ["HANDOFF_SHA"])
    (root / "selfqa-cross-engine-source-review.json").write_bytes(json_bytes(output))
    print("SELFQA_CROSS_ENGINE_SOURCE_REVIEW " + json.dumps(
        {k: v for k, v in output.items() if k not in {"rows", "review_queue", "historical_pointer_reviews", "historical_staging", "historical_candidate_ledger", "historical_fact_review", "historical_fact_ledger", "food_review", "food_candidate_ledger", "stable_candidate_comparison"}}, ensure_ascii=False))

if __name__ == "__main__":
    main()
