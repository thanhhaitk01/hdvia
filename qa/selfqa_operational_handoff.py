"""Read-only scoped operational research handoff; no collection or publication."""
import json
import os
import subprocess
from collections import Counter
from pathlib import Path
from selfqa_research_queue import digest, json_bytes, require
from selfqa_feedback_loop import offline

LANE="HOLD_LIVE_PROVIDER_ACCEPTANCE"

def operational_cases(handoff, report_raw, target):
    report=json.loads(report_raw)
    require(digest(report_raw)==handoff["report_sha256"],"Report digest mismatch")
    require(report["target_sha"]==target==handoff["target_sha"]==handoff["checkout_sha"],
            "Operational target mismatch")
    require(report["questions_evaluated"]==handoff["evaluated"]==300 and
            report["passed"]==handoff["passed"] and
            len(report["failures"])==report["failed"]==handoff["failed"]==300-report["passed"],
            "Report inventory mismatch")
    source={}
    for row in report["failures"]:
        if row["evidence_layer"]!="DYNAMIC_OR_OPERATIONAL":
            continue
        q=row["query"]
        cid=digest(json.dumps([row["entity_name"],row["expected_domain"],q],
                              ensure_ascii=False).encode())
        require(cid not in source and row["ok"] is False and isinstance(q,str) and
                0<len(q)<=1500,"Invalid or duplicate operational case")
        source[cid]=row
    cases=[r for r in handoff["cases"] if r["lane"]==LANE]
    require(len(cases)==len(source)==handoff["lanes"].get(LANE,0) and
            len({r["case_id"] for r in cases})==len(cases),"Operational inventory mismatch")
    out=[]
    for case in cases:
        r=source.get(case["case_id"])
        require(r is not None and case["subject"]==r["entity_name"] and
                case["domain"]==r["expected_domain"] and
                case["layer"]==r["evidence_layer"] and
                case["failures"]==r["failures"],"Operational case mismatch")
        out.append({**case,"question":r["query"]})
    return out

def plan(cases, recognize, research):
    rows=[]
    for case in cases:
        domain=case["domain"]
        rec=recognize(case["question"])
        entities=rec.get("entities",[])
        observed=[{"entity_id":e.get("entity_id"),"name":e.get("name")}
                  for e in entities]
        expected_count=2 if domain=="ROUTE" else 1
        ids=[e["entity_id"] for e in observed]
        matched=(not rec.get("ambiguities") and not rec.get("unresolved_specific")
                 and len(entities)==expected_count and all(isinstance(i,str) and i for i in ids)
                 and len(set(ids))==expected_count
                 and any(e["name"]==case["subject"] for e in observed)
                 and all(e.get("is_geographic") is True and
                         e.get("recognition_status")!="PENDING_OFFICIAL_RECONCILIATION"
                         for e in entities))
        task=None
        if matched:
            subject=next(e for e in observed if e["name"]==case["subject"])
            plans=research.plan([{"question_id":"selfqa-operational:"+case["case_id"],
                 "entity_id":subject["entity_id"],"entity":case["subject"],
                 "domain":domain,"question":case["question"],
                 "review_only":True,"execution_authorized":False,
                 "source_read_authorized":False,"publication_policy":"REVIEW_REQUIRED",
                 "curator_approved_for_publication":False}])
            require(len(plans)==1,"Missing operational plan")
            task=plans[0]
            task.pop("created_at",None)
            # Explicitly bind both recognized endpoints but do not infer
            # direction from recognizer ordering or authorize provider calls.
            task["recognized_scope"]=observed
            task["route_direction_review_required"]=domain=="ROUTE"
        rows.append({"case_id":case["case_id"],"subject":case["subject"],
                     "domain":domain,"question":case["question"],
                     "recognized_scope":observed,"task":task,
                     "status":"WAIT_APPROVED_EXECUTOR" if matched else "HOLD_IDENTITY_REVIEW",
                     "source_read_authorized":False,"execution_authorized":False,
                     "publication_authorized":False,"quality_gap_closed":False})
    return rows

def run():
    root=Path("qa-results")
    raw=(root/"selfqa-handoff.json").read_bytes()
    target=os.environ["SELFQA_TARGET_SHA"]
    require(digest(raw)==os.environ["HANDOFF_SHA"],"Handoff digest mismatch")
    require(target==subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "Checkout mismatch")
    report_raw=Path("data/self_qa/latest_report.json").read_bytes()
    cases=operational_cases(json.loads(raw),report_raw,target)
    with offline():
        from knowledge_recognition import recognize
        from research_brain import ResearchBrain
        rows=plan(cases,recognize,ResearchBrain())
    result={"policy":"SELFQA_OPERATIONAL_RESEARCH_HANDOFF_ONLY",
            "target_sha":target,"report_sha256":digest(report_raw),"handoff_sha256":digest(raw),
            "cases_total":len(rows),"by_domain":dict(Counter(r["domain"] for r in rows)),
            "states":dict(Counter(r["status"] for r in rows)),"tasks":rows,
            "external_calls":0,"published":0,"quality_gaps_closed":0,
            "formal_acceptance":"LOCKED"}
    (root/"selfqa-operational-handoff.json").write_bytes(json_bytes(result))
    print("SELFQA_OPERATIONAL_HANDOFF "+json.dumps({k:v for k,v in result.items() if k!="tasks"}))

if __name__=="__main__":
    run()
