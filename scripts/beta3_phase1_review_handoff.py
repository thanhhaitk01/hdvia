"""Phase 1 human-review handoff and auditable acceptance gate.
Exports unanswered review records in bounded batches. Does not invent reviewers
or approve evidence. Never writes to runtime knowledge stores.
"""
import argparse
import hashlib
import json
from pathlib import Path
from scripts.beta3_review_acceptance import acceptance_report

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]

def write_jsonl(path,rows):
    Path(path).write_text("".join(json.dumps(row,ensure_ascii=False)+"\n" for row in rows),encoding="utf-8")

def export_batches(queue,output,batch_size=200):
    if not 1<=batch_size<=500:
        raise ValueError("batch size out of bounds")
    ids=[row["case_id"] for row in queue]
    if len(set(ids))!=len(ids):
        raise ValueError("duplicate case")
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    batches=[]
    for start in range(0,len(queue),batch_size):
        rows=queue[start:start+batch_size]
        packet=[{"case_id":r["case_id"],"question":r["question"],"group":r["group"],
                 "question_digest":digest(r["question"]),"status":"UNREVIEWED","expected":None,
                 "evidence":[],"reviewer":None,"reviewed_at":None,"origin":None,"revision":None}
                for r in rows]
        name=f"review-{start//batch_size+1:03d}.jsonl"
        write_jsonl(output/name,packet)
        batches.append({"file":name,"count":len(packet),"digest":digest(packet)})
    manifest={"queue_digest":digest(queue),"total":len(queue),"batch_size":batch_size,
              "batches":batches,"approved":0,"accuracy":None}
    (output/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return manifest

def gate(queue,reviews,outcomes):
    cases={r["case_id"]:r for r in queue}
    for r in reviews:
        case=cases.get(r["case_id"])
        if not case or r.get("question_digest")!=digest(case["question"]):
            raise ValueError("review question changed or unknown")
        if not all(isinstance(e,dict) and str(e.get("url") or "").startswith("https://")
                   and str(e.get("locator") or "").strip() for e in r.get("evidence",[])):
            raise ValueError("review evidence must provide HTTPS URL and source locator")
    frozen={r["case_id"]:digest(r) for r in reviews}
    for result in outcomes:
        if result.get("review_digest")!=frozen.get(result["case_id"]) or result["case_id"] not in frozen:
            raise ValueError("review snapshot mismatch")
        if not str(result.get("evaluator") or "").strip() or not str(result.get("answer_digest") or "").strip():
            raise ValueError("missing evaluator or answer digest")
    report=acceptance_report(queue,reviews,outcomes)
    report["queue_digest"]=digest(queue)
    report["status"]="READY_FOR_HUMAN_ACCEPTANCE_DECISION" if report["full_corpus_reviewed_and_tested"] else "BLOCKED_PENDING_REVIEW_OR_SCORING"
    report["phase_locked"]=False
    return report

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--queue",required=True)
    sub=parser.add_subparsers(dest="command",required=True)
    export=sub.add_parser("export")
    export.add_argument("--output",required=True)
    export.add_argument("--batch-size",type=int,default=200)
    score=sub.add_parser("gate")
    score.add_argument("--reviews",required=True)
    score.add_argument("--outcomes",required=True)
    a=parser.parse_args()
    queue=read_jsonl(a.queue)
    result=export_batches(queue,a.output,a.batch_size) if a.command=="export" else gate(queue,read_jsonl(a.reviews),read_jsonl(a.outcomes))
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
