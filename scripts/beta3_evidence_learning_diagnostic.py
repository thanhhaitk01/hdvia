"""Phase 1: inspect typed evidence coverage and simulate learning gap policy.
No external fetch, publication, or official factual accuracy score.
"""
import argparse
from collections import Counter,defaultdict
from pathlib import Path
from types import SimpleNamespace
import json
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from knowledge_layer import load_typed_claims
from knowledge_synthesis import collect_facet
from autonomous_learning_loop import plan_typed_gaps,TYPED_DOMAINS
from research_brain import ResearchBrain

def diagnose(queue,claims=None):
    claims=load_typed_claims() if claims is None else claims
    index=defaultdict(list)
    for row in claims:
        if row.get("status")=="VERIFIED" and not row.get("valid_to") and row.get("sources") and any(isinstance(p,dict) and p.get("source") for p in row.get("provenance") or []):
            index[(row.get("entity_id"),row.get("topic_id"))].append(row)
    groups=defaultdict(Counter); details=[]
    for case in queue:
        group=case["group"]
        if group not in {"knowledge","learning"}: continue
        eid=case["candidate_subject_ids"][0]; topic=case["candidate_topic_ids"][0]
        row={"case_id":case["case_id"],"group":group,"entity_id":eid,"topic_id":topic}
        try:
            if group=="knowledge":
                facts,conflicts=collect_facet(index[(eid,topic)],lambda r:r["value"].strip() if isinstance(r.get("value"),str) else "",topic)
                outcome="CONFLICT" if conflicts else "TYPED_EVIDENCE_PRESENT" if facts and all(f.get("source_urls") for f in facts) else "TYPED_EVIDENCE_MISSING"
            elif topic not in TYPED_DOMAINS:
                outcome="TOPIC_NOT_SUPPORTED_BY_TYPED_LEARNING"
            else:
                entity={"entity_id":eid,"name":"QA fixture","recognition_status":"ADMIN_REFERENCE","topics":[topic]}
                orch=SimpleNamespace(research=ResearchBrain(),completion_ledger=SimpleNamespace(get=lambda _:None))
                tasks,_=plan_typed_gaps(orch,cap=1,entities=[entity],claims=[])
                revoked={"entity_id":eid,"topic_id":topic,"status":"REVOKED","value":"QA fixture","sources":["https://example.invalid/qa"],"provenance":[{"source":"QA fixture"}]}
                retry,_=plan_typed_gaps(orch,cap=1,entities=[entity],claims=[revoked])
                valid={**revoked,"status":"VERIFIED"}
                complete,_=plan_typed_gaps(orch,cap=1,entities=[entity],claims=[valid])
                def correct(ts):
                    return len(ts)==1 and ts[0]["entity_id"]==eid and ts[0]["topic_id"]==topic and ts[0]["typed_research_review_required"] is True
                outcome="GAP_POLICY_MATCH" if correct(tasks) and correct(retry) and not complete else "GAP_POLICY_MISMATCH"
        except Exception as exc:
            outcome="ERROR";row["error_type"]=type(exc).__name__
        row["diagnostic"]=outcome
        details.append(row);groups[group][outcome]+=1
    return {"scope":"TYPED_COVERAGE_AND_SIMULATED_LEARNING_DIAGNOSTIC",
            "total":len(details),"groups":{g:dict(c) for g,c in groups.items()},
            "official_accuracy":None,"independent_reviewed":0,"results":details,
            "limitations":["Typed claims only, not the entire legacy warehouse or live retrieval.",
                           "Learning tests simulate gap planning, not a live research cycle or actual promotion.",
                           "No claims independently reviewed or published by this diagnostic."]}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--queue",default="beta3-question-review-queue.jsonl")
    p.add_argument("--output",default="beta3-evidence-learning-diagnostic.json")
    a=p.parse_args()
    queue=[json.loads(l) for l in Path(a.queue).read_text(encoding="utf-8").splitlines() if l.strip()]
    result=diagnose(queue)
    Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="results"},ensure_ascii=False,indent=2))
