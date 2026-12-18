"""Bounded shadow research worker for public tourism knowledge gaps.

Uses the existing catalog planner, reference collector and durable method
history. No user data, transport inventory, paid AI, generic geocoding,
production database, claims publication or source-code changes.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.audit_recognition_knowledge import inventory
from recognition_gap_queue import plan
from research_completion_ledger import ResearchCompletionLedger
from intelligence_orchestrator import IntelligenceOrchestrator
from public_apis import PublicProvider
from source_registry import SOURCES, source_keys_for
from research_advisory_bridge import (plan_runtime_gaps,update_runtime_history,
    plan_reference_reads,plan_alternate_sources,plan_independent_identity_checks)
from hdvia_automation_control import require

POLICY="B09_PUBLIC_TOURISM_SHADOW_WORKER_V1"
NAMES={"Măng Đen","Hội An","Huế","Đà Lạt","Sa Pa","Ninh Bình","Đà Nẵng","Hạ Long",
       "Mỹ Sơn","Cần Thơ","Phú Quốc","Mù Cang Chải","Mai Châu","Tam Đảo",
       "Mộc Châu","Hà Giang","Tràng An","Cát Bà","Nha Trang","Hà Tiên",
       "Bắc Hà","Đồng Văn","Bảo Lộc","Quy Nhơn"}
MAX_TASKS=4
MAX_ATTEMPTS=6
MAX_CALLS=2
MAX_TOTAL=16
ALLOWED={"wikipedia":"https://vi.wikipedia.org","wikidata":"https://www.wikidata.org",
         "wikivoyage":"https://vi.wikivoyage.org"}
STOP={"REVIEW_IDENTITY_CANDIDATE","REVIEW_CANDIDATE_EVIDENCE",
      "CHECK_INDEPENDENT_SCOPED_IDENTITY","WAIT_PROVIDER_RECOVERY"}

def choose_tasks(root,inv):
    require(not inv.get("errors"),"invalid public catalog")
    sample=[]
    extra=[]
    for row in inv["gaps"]:
        if row.get("kind") not in {"destination","tourism-hub"} or row.get("name") not in NAMES or not row.get("province"):
            continue
        fields=[f for f in ("history","culture") if f in row.get("missing_catalog_fields",[])]
        if fields:
            if row["kind"]=="destination":
                sample.append({**row,"missing_catalog_fields":fields[:1]})
                if len(fields)>1:
                    extra.append({**row,"missing_catalog_fields":fields[1:]})
            else:
                extra.append({**row,"missing_catalog_fields":fields[:1]})
    sample.sort(key=lambda r:(r["name"],r["province"]))
    extra.sort(key=lambda r:(r["name"],r["province"]))
    ledger=ResearchCompletionLedger(root)
    tasks,_,_=plan(root,{"gaps":sample},ledger,MAX_TASKS)
    # Preserve the existing batch first, then append distinct public tourism gaps.
    additional,_,_=plan(root,{"gaps":extra},ledger,MAX_TASKS*2)
    used={t["task_id"] for t in tasks}
    for t in additional:
        if len(tasks)>=MAX_TASKS:
            break
        if t["task_id"] not in used:
            tasks.append(t)
            used.add(t["task_id"])
    require(0<len(tasks)<=MAX_TASKS,"no approved public tourism gaps")
    require(all(t["entity"] in NAMES and t["domain"] in {"HISTORY","CULTURE"}
                and t.get("curator_approved_for_publication") is False for t in tasks),
            "task scope mismatch")
    return tasks

def identity(tasks):
    return hashlib.sha256(json.dumps([(t["task_id"],t["candidate_id"],t["entity"],
                                      t["province"],t["domain"]) for t in tasks],
                                     ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def validated_history(tasks,previous):
    if not previous:
        return {}
    exact_scope=previous.get("task_set_sha256")==identity(tasks)
    # One reviewed migration from the previously successful one-task live
    # checkpoint. The old task must remain unchanged at the head of the batch.
    extension=(os.getenv("HDVIA_B09_ALLOW_SCOPE_EXTENSION")=="1"
               and previous.get("mode")=="LIVE" and previous.get("tasks")==1
               and len(tasks)>1
               and previous.get("task_set_sha256")=="e69f37d07c704906be4a1699c4e3953060f15ec57fc0ee22a8cfc1ea35ce1409"
               and identity(tasks[:1])==previous["task_set_sha256"])
    require(previous.get("policy")==POLICY and (exact_scope or extension)
            and previous.get("external_ai_calls")==previous.get("production_writes")==previous.get("published")==0,
            "checkpoint scope changed; migration required")
    history=update_runtime_history(previous["history"],{"policy":"RUNTIME_GAP_ADVISORY_SHADOW_ONLY",
                    "external_ai_calls":0,"published":0,"rows":[]})
    known={t["task_id"]:t["candidate_id"] for t in tasks}
    require(all(tid in known and known[tid]==r["candidate_id"]
                and r["attempts"]<=MAX_ATTEMPTS
                and all(o["method_id"] in {"SCOPED_ALTERNATE_TEXT_SEARCH","SCOPED_REFERENCE_READ"}
                        and len(o["source_ids"])==1 and o["source_ids"][0] in ALLOWED
                        and o["count"]==1 for o in r["observations"])
                and sum(o["count"] for o in r["observations"])==r["attempts"]
                for tid,r in history["entries"].items()),"invalid bounded research history")
    require(sum(r["attempts"] for r in history["entries"].values())<=MAX_TOTAL,"total budget")
    return history

def next_task(tasks,history):
    entries=history.get("entries",{})
    reads={r["task_id"]:r for r in plan_reference_reads(tasks,history)["rows"]}
    alternates={r["task_id"]:r for r in plan_alternate_sources(tasks,history)["rows"]}
    # Complete eligible reference reads before creating new searches.
    for task in tasks:
        record=entries.get(task["task_id"],{})
        if record.get("attempts",0)>=MAX_ATTEMPTS or any(o["action"] in STOP for o in record.get("observations",[])):
            continue
        r=reads.get(task["task_id"])
        if r:
            return {**task,"research_reference_review":{"source_id":r["source_id"],"reference_id":r["reference_id"]}}
    for task in tasks:
        record=entries.get(task["task_id"],{})
        if record.get("attempts",0)>=MAX_ATTEMPTS or any(o["action"] in STOP for o in record.get("observations",[])):
            continue
        if not record:
            if "wikipedia" in source_keys_for(task["domain"]):
                return {**task,"research_alternate_source":"wikipedia"}
        else:
            r=alternates.get(task["task_id"])
            if r and r.get("source_id") in ALLOWED:
                return {**task,"research_alternate_source":r["source_id"]}
    return None

def run_cycle(previous,*,mock=False):
    real_get=PublicProvider.get
    calls=[]
    with tempfile.TemporaryDirectory(prefix="hdvia-b09-shadow-") as tmp:
        root=Path(tmp)
        tasks=choose_tasks(root,inventory())
        history=validated_history(tasks,previous)
        if not history:
            history=update_runtime_history({},{"policy":"RUNTIME_GAP_ADVISORY_SHADOW_ONLY",
                    "external_ai_calls":0,"published":0,"rows":[]})
        initial=sum(r["attempts"] for r in history["entries"].values())
        for _ in range(min(MAX_CALLS,MAX_TOTAL-initial)):
            selected=next_task(tasks,history)
            if selected is None:
                break
            review=selected.get("research_reference_review")
            expected=review["source_id"] if review else selected["research_alternate_source"]
            require(SOURCES[expected]["policy"]=="ALLOWED_AUTO" and not SOURCES[expected].get("requires_key"),
                    "source policy")
            def bounded(provider,path,params,**kw):
                require(len(calls)<MAX_CALLS and provider.name==expected and provider.base_url==ALLOWED[expected]
                        and path=="/w/api.php" and kw=={"timeout":8,"max_attempts":1,"follow_redirects":False},
                        "unexpected source request")
                require(params.get("action")==("wbgetentities" if review and expected=="wikidata"
                        else "wbsearchentities" if expected=="wikidata" else "query"),"unexpected request method")
                calls.append({"source":expected,"operation":"READ" if review else "SEARCH","http_ok":False})
                if mock:
                    if review:
                        if expected=="wikidata":
                            raw={"entities":{review["reference_id"]:{"id":review["reference_id"],"lastrevid":123,
                                 "labels":{"vi":{"value":selected["entity"]}},
                                 "descriptions":{"vi":{"value":selected["province"]}}}}}
                        else:
                            pid=review["reference_id"].split(":")[1]
                            raw={"query":{"pages":{pid:{"pageid":int(pid),"title":selected["entity"],
                                 "extract":selected["province"],"lastrevid":123}}}}
                    else:
                        raw={"search":[{"id":"Q123","label":selected["entity"]}]} if expected=="wikidata" else {
                             "query":{"search":[{"pageid":123,"title":selected["entity"]}]}}
                    response={"ok":True,"data":raw,"attempts":1}
                else:
                    response=real_get(provider,path,params,**kw)
                calls[-1]["http_ok"]=response.get("ok") is True
                return response
            with patch.dict(os.environ,{"HDVIA_RESEARCH_ADVISORY_SHADOW":"1","HDVIA_RESEARCH_ALTERNATE_ENABLED":"1",
                  "HDVIA_API_USER_AGENT":"HDVIA-B09-Shadow/1.0 (+https://hdvia.vn; bounded public tourism references)"},clear=True), \
                 patch.object(PublicProvider,"get",new=bounded), \
                 patch("source_research_engine._resolve_coordinates",side_effect=AssertionError("geocoding forbidden")):
                execution=IntelligenceOrchestrator(root).execute_research_cycle(
                    {"research":{"tasks":[selected]}},max_tasks=1,source_limit=1)
                require(execution["executed_tasks"]==1 and execution["verified_claims"]==execution["promoted_claims"]==0,
                        "unexpected publication")
                report=plan_runtime_gaps([selected],execution)
                require(len(report["rows"])==1,"missing task outcome")
                history=update_runtime_history(history,report)
            if calls and not calls[-1]["http_ok"]:
                break
        total=sum(r["attempts"] for r in history["entries"].values())
        require(total-initial==len(calls),"call and attempt mismatch")
        independent=plan_independent_identity_checks(tasks,history)
        return {"policy":POLICY,"task_set_sha256":identity(tasks),"tasks":len(tasks),
                "mode":"MOCK" if mock else "LIVE","history":history,
                "prior_attempts":initial,"new_attempts":total-initial,"total_attempts":total,
                "source_calls":len(calls),"calls":calls,"identity_review_pending":independent["planned_tasks"],
                "next_work_available":total<MAX_TOTAL and next_task(tasks,history) is not None,
                "external_ai_calls":0,"production_writes":0,"verified_claims":0,"published":0}

def main():
    require(os.getenv("GITHUB_ACTIONS")=="true" and os.getenv("HDVIA_B09_SHADOW_ENABLED")=="1",
            "explicit isolated worker opt-in required")
    # Exercise two mock cycles and their serialized restart before any live work.
    first=run_cycle({},mock=True)
    resumed=run_cycle(json.loads(json.dumps(first)),mock=True)
    require(first["new_attempts"]==2 and resumed["prior_attempts"]==first["total_attempts"]
            and resumed["total_attempts"]>=first["total_attempts"],"checkpoint replay contract")
    path=Path("restored-b09/b09-shadow-state.json")
    if path.exists():
        require(path.stat().st_size<=1048576,"checkpoint too large")
        previous=json.loads(path.read_text(encoding="utf-8"))
        require(previous.get("mode")=="LIVE","cannot restore mock as live")
    else:
        require(os.getenv("HDVIA_B09_ALLOW_BOOTSTRAP")=="1","prior checkpoint required")
        previous={}
    result=run_cycle(previous)
    out=Path("qa-results/b09-shadow-state.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="history"},ensure_ascii=False))
if __name__=="__main__":
    main()
