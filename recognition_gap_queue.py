"""Bounded research for recognized names without complete knowledge.

The existing research pipeline receives candidates, never publication approval.
Only public catalog identities are used; no user conversation is read.
"""
import hashlib
import json
from pathlib import Path
from collections import Counter
from research_brain import ResearchBrain

TOPICS = {
    "overview": ("GENERAL", "Đặc điểm chính của {subject} là gì?"),
    "history": ("HISTORY", "Lịch sử và mốc tiêu biểu của {subject} là gì?"),
    "culture": ("CULTURE", "Đặc điểm văn hóa của {subject} là gì?"),
    "food": ("FOOD", "Đặc sản có nguồn xác nhận gắn trực tiếp với {subject} là gì?"),
    "highlights": ("TOURISM", "Những điểm tham quan tiêu biểu tại {subject} là gì?"),
}

def _load(path):
    try:
        state=json.loads(path.read_text(encoding="utf-8"))
        return state if isinstance(state,dict) else {}
    except (OSError,ValueError):
        return {}

def plan(root, report, ledger, limit, *, retain_pending_review=False, skip_task_ids=()):
    root=Path(root)
    state=_load(root/"data/acquisition/recognition_gap_queue.json")
    entries=state.get("entries") or {}
    rows={}
    # Stable identities are scoped by name, administrative parent and kind.
    # Do not infer geographic ownership or give candidates canonical IDs.
    for row in report.get("gaps",[]):
        if not isinstance(row,dict) or not row.get("name") or not row.get("province"): continue
        if row.get("kind") not in {"destination","landmark","tourism-hub"}: continue
        identity=json.dumps([row["name"],row["province"],row["kind"]],ensure_ascii=False,separators=(",",":"))
        cid="gap:"+hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        missing=[field for field in row.get("missing_catalog_fields",[]) if field in TOPICS]
        if not missing and not row.get("has_source_claims"): missing=["overview"]
        for field in missing:
            domain,template=TOPICS[field]
            # A standalone landmark should not be assigned a food speciality
            # or a list of subordinate attractions without separate review.
            if row["kind"]=="landmark" and field in {"food","highlights"}: continue
            key=cid+":"+field
            rows[key]=(row,cid,domain,template)
    if not rows or limit<=0: return [],rows,state
    keys=sorted(rows)
    cursor=str(state.get("cursor") or "")
    ordered=[k for k in keys if k>cursor]+[k for k in keys if k<=cursor]
    tasks=[]
    for key in ordered:
        prior=entries.get(key,{})
        # Evidence ready for human/curator review does not need repeated fetch.
        if prior.get("status")=="EVIDENCE_REVIEW_REQUIRED": continue
        row,cid,domain,template=rows[key]
        subject=row["name"]+" ("+row["province"]+")"
        q={"entity_id":cid,"candidate_id":cid,"entity":row["name"],"province":row["province"],
           "domain":domain,"question":template.format(subject=subject),
           "question_id":key,"status":"OPEN","candidate_status":"PENDING_ENTITY_RESOLUTION",
           "identity_resolution_status":"UNRESOLVED","curator_approved_for_publication":False}
        task=ResearchBrain().plan([q],max_tasks=1)[0]
        task["recognition_gap_key"]=key
        if task["task_id"] in skip_task_ids: continue
        if ledger.is_completed(task):
            # A crash between collection and handoff must not hide the
            # completed-but-unreviewed task from the exact QA worker.
            if not retain_pending_review or ledger.pending_quality_review(task) is None:
                continue
        tasks.append(task)
        if len(tasks)>=limit: break
    return tasks,rows,state

def persist(root, rows, prior, tasks, execution):
    path=Path(root)/"data/acquisition/recognition_gap_queue.json"
    entries=dict(prior.get("entries") or {})
    results={r.get("task_id"):r for r in execution.get("collected",[]) if isinstance(r,dict)}
    cursor=prior.get("cursor","")
    attempted=0
    for task in tasks:
        result=results.get(task["task_id"])
        if result is None: continue
        key=task["recognition_gap_key"]
        pipe=result.get("internet_pipeline") or {}
        evidence=pipe.get("evidence") or {}
        if (pipe.get("promotion") or {}).get("promoted"):
            raise RuntimeError("Recognition gap candidate bypassed publication gate")
        status="CONFLICT_REVIEW" if evidence.get("conflicts") else (
            "EVIDENCE_REVIEW_REQUIRED" if evidence.get("selected") else "RETRY_REQUIRED")
        entries[key]={"status":status,"attempts":int(entries.get(key,{}).get("attempts",0))+1,
                      "evidence_status":evidence.get("status")}
        cursor=key
        attempted+=1
    counts=Counter(entries.get(key,{}).get("status","WAITING_RESEARCH") for key in rows)
    payload={"version":"1.0","cursor":cursor,"total":len(rows),"counts":dict(counts),
             "entries":{k:v for k,v in entries.items() if k in rows},
             "policy":"Research only; identity and curator review required before publication."}
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)
    return {"total":len(rows),"counts":dict(counts),"attempted_this_cycle":attempted}
