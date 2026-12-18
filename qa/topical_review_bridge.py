"""Exact-scope bridge for actual answer-depth diagnostics in isolated QA.

The prior diagnostic is not a factual verdict. Re-run a bounded subset of
topical probes with the current application's public reader; route remaining
explicit facets to the existing ResearchBrain. All tasks stay review-only.
"""
import hashlib
import json
from collections import Counter
from knowledge_claims import explicit_topic_id
from knowledge_integrity import record_bytes,content_digest

MAX_RETEST=12
MAX_TASKS=100

def plan_topical_review(report,*,target,run_number,engine):
    from knowledge_recognition import recognize
    from knowledge_cognition import plan_query
    from research_brain import ResearchBrain
    from cognitive_evidence_bridge import typed_review
    if report.get("target_sha")!=target or report.get("publication_authorized") is not False:
        raise ValueError("Depth review checkout or policy mismatch")
    tasks=(report.get("response_quality") or {}).get("review_tasks",[])
    if not isinstance(tasks,list) or len(tasks)>MAX_TASKS:
        raise ValueError("Depth review exceeds bounded inventory")
    topical=sorted((r for r in tasks if r.get("lane")=="TOPICAL_EVIDENCE_AND_EDITORIAL_REVIEW"),
                   key=lambda r:r["task_id"])
    if len({r["task_id"] for r in topical})!=len(topical):
        raise ValueError("Duplicate review identity")
    start=(run_number-1)*MAX_RETEST%max(1,len(topical))
    selected={r["task_id"] for r in (topical[start:]+topical[:start])[:MAX_RETEST]}
    rows=[]
    for task in topical:
        q=task["question"]
        intent=task["intent"]
        row={"review_task_id":task["task_id"],"question":q,"intent":intent,
             "entity_ids":task["entity_ids"],"focus":task["focus"],
             "required_evidence":task["required_evidence"],"state":"WAIT_EXACT_SCOPE_REVIEW",
             "review_only":True,"execution_authorized":False,"source_read_authorized":False,
             "publication_authorized":False,"quality_gap_closed":False}
        recognition=recognize(q)
        entities=recognition.get("entities",[])
        if (len(entities)!=1 or recognition.get("ambiguities") or recognition.get("unresolved_specific")
                or task["entity_ids"]!=[entities[0].get("entity_id")]):
            rows.append(row);continue
        eid=entities[0]["entity_id"]
        name=entities[0]["name"]
        plan=plan_query(q,recognition,intent)
        jobs=(plan or {}).get("jobs",[])
        scopes=sorted({j["facet"] for j in jobs if j.get("entity",{}).get("entity_id")==eid
                       and explicit_topic_id(j.get("facet"))})
        if not scopes or len(scopes)>16:
            rows.append(row);continue
        if task["task_id"] in selected:
            answer=engine.answer(q,allow_inline_research=False)
            review=typed_review(answer)
            row["actual_answer_sha256"]=content_digest(record_bytes({"answer":str(answer.get("answer") or "")}))
            row["actual_answer_status"]=answer.get("data_status")
            row["traceability"]=review["status"]
            row["retested"]=True
            matrix={(r["entity_id"],r["topic_id"]):r["state"] for r in review.get("matrix",[])}
            missing=[s for s in scopes if matrix.get((eid,s))!="TRACEABLE"]
            row["state"]="TRACEABLE_RETEST_EDITORIAL_REVIEW_REQUIRED" if not missing and review["status"]=="TRACEABLE_SCOPE" else "EXACT_EVIDENCE_REVIEW_REQUIRED"
        else:
            missing=scopes
            row["state"]="WAIT_BOUNDED_RETEST"
        row["requested_scopes"]=[{"entity_id":eid,"topic_id":s} for s in scopes]
        row["remaining_scopes"]=[{"entity_id":eid,"topic_id":s} for s in missing]
        requests=[{"question_id":task["task_id"]+":"+s,"question":q,"entity_id":eid,"entity":name,
                   "domain":intent,"topic_id":s,"required_claim_scopes":[{"entity_id":eid,"topic_id":s}],
                   "review_only":True,"execution_authorized":False,"source_read_authorized":False,
                   "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
                  for s in missing]
        plans=ResearchBrain().plan(requests,max_tasks=max(1,len(requests)))
        row["research_plans"]=[{"task_id":p["task_id"],"question_id":p["question_id"],
             "topic_id":p["topic_id"],"required_claim_scopes":p["required_claim_scopes"],
             "reference_plan":p["alternative_reference_plan"],
             "review_only":True,"execution_authorized":False,"source_read_authorized":False,
             "publication_authorized":False} for p in plans]
        rows.append(row)
    return {"policy":"TOPICAL_REVIEW_BRIDGE_ONLY","target_sha":target,
            "topical_tasks":len(topical),"retested":sum(bool(r.get("retested")) for r in rows),
            "states":dict(Counter(r["state"] for r in rows)),
            "research_plans":sum(len(r.get("research_plans",[])) for r in rows),
            "rows":rows,"score_delta":0,"quality_gaps_closed":0,
            "external_calls":0,"publication_authorized":False}
