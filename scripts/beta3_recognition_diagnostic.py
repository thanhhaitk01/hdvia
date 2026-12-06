"""Phase 1 diagnostic: compare candidate identity prompts to a pinned external
reference. Not legal certification and not independent human-reviewed accuracy.
Read-only; no publication, provider research, or runtime DB writes.
"""
import argparse
import json
from collections import Counter
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from knowledge_recognition import recognize,normalize
from scripts.validate_admin_reference import UPSTREAM_COMMIT,SOURCE_URL

def diagnose(queue,reference,recognizer=recognize):
    metadata=reference.get("metadata",{})
    if metadata.get("upstream_commit")!=UPSTREAM_COMMIT or not metadata.get("validation_report",{}).get("ok"):
        raise ValueError("reference not validated or revision mismatch")
    units={}
    for row in reference["communes"]:
        key="adm-commune:"+str(row["ma_xa"])
        if key in units: raise ValueError("duplicate reference identity")
        units[key]=row
    rows=[]
    for case in queue:
        if case["group"]!="recognition": continue
        expected_ids=case.get("candidate_subject_ids") or []
        if len(expected_ids)!=1: raise ValueError("unexpected recognition case shape")
        eid=expected_ids[0]
        unit=units.get(eid)
        if not unit:
            rows.append({"case_id":case["case_id"],"diagnostic":"REFERENCE_MISSING","expected_id":eid})
            continue
        # Confirm question actually contains the independently sourced name
        # and parent. Do not assume the generator's candidate ID is correct.
        question=" "+normalize(case["question"])+" "
        name=normalize(unit.get("ten"))
        parent=normalize(unit.get("ten_tinh"))
        short_parent=parent.removeprefix("tỉnh ").removeprefix("thành phố ")
        if not name or not parent or (" "+name+" " not in question) or not any(" "+p+" " in question for p in (parent,short_parent) if p):
            rows.append({"case_id":case["case_id"],"diagnostic":"REFERENCE_SCOPE_MISMATCH","expected_id":eid})
            continue
        try:
            result=recognizer(case["question"])
            found=[e.get("entity_id") for e in result.get("entities",[]) if e.get("entity_type")=="COMMUNE"]
            state=result.get("status")
            category=("MATCH" if state=="RECOGNIZED" and found==[eid] else
                      "AMBIGUOUS" if state=="AMBIGUOUS" else "MISSING" if not found else "WRONG_OR_EXTRA_ID")
            rows.append({"case_id":case["case_id"],"diagnostic":category,"expected_id":eid,
                         "observed_ids":found,"recognition_status":state})
        except Exception as exc:
            rows.append({"case_id":case["case_id"],"diagnostic":"ERROR","error_type":type(exc).__name__})
    counts=Counter(r["diagnostic"] for r in rows)
    return {"scope":"PROVISIONAL_EXTERNAL_REFERENCE_DIAGNOSTIC","reference":SOURCE_URL,
            "reference_revision":UPSTREAM_COMMIT,"total":len(rows),"counts":dict(counts),
            "match_rate":round(counts["MATCH"]/len(rows),6) if rows else None,
            "official_accuracy":None,"independent_reviewed":0,"results":rows,
            "limitations":["Pinned non-official external reference, possibly shared with input catalog",
                           "Identity consistency only; does not verify legal status, facts or complete answers",
                           "No cases promoted to approved review by this diagnostic"]}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--queue",default="beta3-question-review-queue.jsonl")
    p.add_argument("--reference",required=True)
    p.add_argument("--output",default="beta3-recognition-diagnostic.json")
    args=p.parse_args()
    queue=[json.loads(line) for line in Path(args.queue).read_text(encoding="utf-8").splitlines() if line.strip()]
    ref=json.loads(Path(args.reference).read_text(encoding="utf-8"))
    result=diagnose(queue,ref)
    Path(args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="results"},ensure_ascii=False,indent=2))
