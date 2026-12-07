"""Phase 2 handoff adapter: exact scope, resumable public-source discovery.
Private claims remain in the owner-supplied V23 file; only cell IDs and
research progress may be exported. No publication or live database writes.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import quote
from hdvia_automation_control import require, digest, read_json
from phase2_source_content_triage import PROVINCES, TOPICS, ANCHORS
from knowledge_gap_engine import KnowledgeGapEngine
from research_brain import ResearchBrain
from learning_priority_engine import LearningPriorityEngine
from public_apis import PublicProvider
from source_registry import allowed_for_auto

STATES={"EXACT_CLAIM_REVIEW_REQUIRED":"EXACT_CLAIM",
        "BASELINE_DEPTH_RESEARCH_REQUIRED":"DEPTH"}
COUNTS={"EXACT_CLAIM":696,"DEPTH":251,"QUALITY_REVIEW":413}
LEAD_STATES={"LEADS_FOUND","NO_LEADS"}
SOURCE="https://vi.wikipedia.org"
MAX_CALLS=251

def scope_rows(scope):
    require(scope["schema"]=="phase2-v23-scope-handoff-v1" and scope["publication_authorized"] is False,"scope gate")
    require(re.fullmatch(r"[a-f0-9]{64}",scope["original_sha256"]) is not None,"input hash")
    require(set(scope["scope"])==set(PROVINCES),"province coverage")
    rows=[]
    for code in sorted(PROVINCES):
        masks=scope["scope"][code]
        require(isinstance(masks,list) and len(masks)==2 and all(re.fullmatch(r"[0-9a-f]{10}",m) for m in masks),"invalid scope mask")
        depth,exact=map(lambda m:int(m,16),masks)
        require(not depth&exact,"overlapping scope")
        for i in range(40):
            t=f"{i+1:02}";cell=f"adm:{code}:topic:{t}"
            lane="DEPTH" if depth&(1<<i) else "EXACT_CLAIM" if exact&(1<<i) else "QUALITY_REVIEW"
            topic="An toàn du lịch dân sự" if t=="34" else TOPICS[t]
            rows.append({"cell_id":cell,"province":PROVINCES[code],"topic":topic,"lane":lane,"topic_id":t,
                         "publication_authorized":False,"verified":False})
    require(Counter(r["lane"] for r in rows)==COUNTS,"unexpected scope counts")
    return rows

def validate_private(scope,path):
    raw=path.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==scope["original_sha256"],"private input hash mismatch")
    q=json.loads(raw)
    require(q["publication_authorized"] is False and q["formal_acceptance"]=="LOCKED","private gate")
    rows=q["rows"];require(len(rows)==1360 and len({r["cell_id"] for r in rows})==1360,"private coverage")
    original={r["cell_id"]:r for r in rows}
    expected=scope_rows(scope)
    for task in expected:
        r=original[task["cell_id"]]
        require(r["province_name"]==task["province"] and r["topic"]==TOPICS[task["topic_id"]],"private identity")
        require(STATES.get(r["state"],"QUALITY_REVIEW")==task["lane"],"private scope changed")
        require(r["verified"] is False and r["publication_authorized"] is False and r["independent_depth_accepted"] is False,"unsafe private row")
        if task["lane"]=="EXACT_CLAIM":
            require(isinstance(r["candidate_record"],dict) and r["candidate_record"]["publication_authorized"] is False,"original claim missing")
    return {"private_input_bound":True,"scope_counts":COUNTS,"verified_facts":0,"publication_authorized":False}

def plan(scope):
    rows=scope_rows(scope)
    qs=[]
    for r in rows:
        question=f'{r["province"]} — {r["topic"]}: '+{"DEPTH":"bổ sung chiều sâu bằng nguồn công khai phù hợp.","EXACT_CLAIM":"đối chiếu dữ kiện gốc với nguồn có thẩm quyền.","QUALITY_REVIEW":"nghiệm thu phạm vi và chất lượng."}[r["lane"]]
        g=KnowledgeGapEngine().detect(question,place=r["province"],domain="GENERAL",coverage=0.0,sources=[])
        qs.append({"question_id":"v23:"+r["cell_id"],"entity_id":r["cell_id"],"entity":r["province"],
                   "question":question,"status":"OPEN","domain":"GENERAL","gap_severity":g["gaps"][0]["severity"]})
    plans=ResearchBrain().plan(qs,max_tasks=1360)
    bycell={p["entity_id"]:p for p in plans}
    require(len(bycell)==1360,"research plan coverage")
    ranked=LearningPriorityEngine().rank([{**r,"task_id":bycell[r["cell_id"]]["task_id"],
          "question":bycell[r["cell_id"]]["question"],"gap_severity":.7,"freshness_need":.4,
          "geo_relevance":1.0,"risk":.4,"source_availability":.5,
          "state":{"DEPTH":"READY_PUBLIC_DISCOVERY","EXACT_CLAIM":"WAITING_PRIVATE_CLAIM_AND_COMPARATOR","QUALITY_REVIEW":"WAITING_FINAL_QUALITY_REVIEW"}[r["lane"]]} for r in rows])
    return ranked

def select_leads(data):
    require(isinstance(data,dict) and not data.get("error") and isinstance(data.get("query"),dict),"bad provider response")
    hits=data["query"].get("search")
    require(isinstance(hits,list),"bad search results")
    out=[];seen=set()
    for h in hits:
        if not isinstance(h,dict) or type(h.get("pageid")) is not int or h["pageid"]<=0 or h["pageid"] in seen or not isinstance(h.get("title"),str) or not h["title"].strip():continue
        if h.get("ns",0)!=0:continue
        seen.add(h["pageid"])
        out.append({"pageid":h["pageid"],"url":SOURCE+"/wiki/"+quote(h["title"].replace(" ","_"),safe=""),"source_family":"wikimedia",
                    "verified":False,"publication_authorized":False})
        if len(out)==3:break
    return out

def load_checkpoint(path,scope,rows):
    if not path.exists():return {"schema":"v23-handoff-checkpoint-v1","scope_hash":digest(scope),"rows":{}}
    data=read_json(path)
    require(data["schema"]=="v23-handoff-checkpoint-v1" and data["scope_hash"]==digest(scope),"checkpoint mismatch")
    ids={r["cell_id"] for r in rows if r["lane"]=="DEPTH"}
    require(set(data["rows"])<=ids,"checkpoint cell mismatch")
    for cid,r in data["rows"].items():
        require(r["state"] in LEAD_STATES and r["verified"] is False and r["publication_authorized"] is False,"unsafe checkpoint")
        require(isinstance(r["leads"],list) and len(r["leads"])<=3 and bool(r["leads"])==(r["state"]=="LEADS_FOUND"),"lead mismatch")
        seen=set()
        for l in r["leads"]:
            require(type(l["pageid"]) is int and l["pageid"]>0 and l["pageid"] not in seen and l["url"].startswith(SOURCE+"/wiki/") and l["source_family"]=="wikimedia" and l["verified"] is False and l["publication_authorized"] is False,"unsafe lead")
            seen.add(l["pageid"])
    return data

def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf8")
    tmp.replace(path)

def cycle(scope,path,provider,*,max_calls=MAX_CALLS,max_seconds=600):
    require(type(max_calls) is int and 1<=max_calls<=MAX_CALLS and 0<max_seconds<=600,"invalid budget")
    require(allowed_for_auto("wikipedia"),"source not authorized")
    rows=plan(scope); cp=load_checkpoint(path,scope,rows);before=len(cp["rows"])
    calls=0;stop="DEPTH_DISCOVERY_COMPLETE";deadline=time.monotonic()+max_seconds
    for row in rows:
        cid=row["cell_id"]
        if row["lane"]!="DEPTH" or cid in cp["rows"]:continue
        if os.getenv("HDVIA_AUTOMATION_STOP","0")!="0":stop="PAUSED";break
        if calls>=max_calls or time.monotonic()>=deadline:stop="BUDGET_OR_TIME_LIMIT";break
        topic=row["topic_id"]
        term="an toàn du lịch dân sự" if topic=="34" else ANCHORS[topic].split(";")[0]
        calls+=1
        response=provider.get("/w/api.php",{"action":"query","list":"search","srsearch":row["province"]+" "+term,
                    "srnamespace":0,"srlimit":5,"format":"json","maxlag":5},timeout=12)
        if not isinstance(response,dict) or response.get("ok") is not True:
            stop="PROVIDER_ERROR_OR_RATE_LIMIT";break
        try:leads=select_leads(response["data"])
        except (KeyError,TypeError,ValueError):
            stop="PROVIDER_ERROR_OR_RATE_LIMIT";break
        cp["rows"][cid]={"state":"LEADS_FOUND" if leads else "NO_LEADS","leads":leads,"verified":False,"publication_authorized":False}
        save(path,cp)
    done=len(cp["rows"])
    for r in rows:
        if r["cell_id"] in cp["rows"]:
            observed=cp["rows"][r["cell_id"]]
            r["state"]="WAITING_FACT_AND_DEPTH_REVIEW"
            r["source_discovery"]=observed
    result={"scope_counts":COUNTS,"scope_hash":digest(scope),"original_sha256":scope["original_sha256"],
       "depth_cells_discovered":done,"depth_cells_not_discovered":251-done,"reused_completed_searches":before,
       "new_searches_completed":done-before,"provider_calls":calls,"stop_reason":stop,
       "exact_claim_cells_waiting":696,"quality_cells_waiting":413,"verified_facts":0,
       "external_ai_calls":0,"publication_authorized":False,"production_write":False,"formal_acceptance":"LOCKED",
       "tasks":rows}
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--scope",type=Path,default=Path("qa/phase2-v23-handoff-scope.json"))
    p.add_argument("--private-input",type=Path)
    p.add_argument("--checkpoint",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--max-calls",type=int,default=MAX_CALLS)
    a=p.parse_args();scope=read_json(a.scope)
    paths=[a.scope,a.checkpoint,a.output]+([a.private_input] if a.private_input else [])
    require(len({p.resolve() for p in paths})==len(paths),"distinct paths required")
    if a.private_input:print(json.dumps(validate_private(scope,a.private_input),ensure_ascii=False))
    result=cycle(scope,a.checkpoint,PublicProvider("wikipedia",SOURCE,"Wikipedia contributors"),max_calls=a.max_calls)
    save(a.output,result)
    print(json.dumps({k:v for k,v in result.items() if k!="tasks"},ensure_ascii=False))
    if result["stop_reason"]=="PROVIDER_ERROR_OR_RATE_LIMIT":raise SystemExit(2)
if __name__=="__main__":main()
