"""B05 handoff: bounded public passenger bus-station name review, QA only.

Uses the governed inventory and public provider. Other tasks remain held.
No coordinates, facility layout, access, operational data or routing.
No raw source content or production writes.
"""
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
import re
import sys
import unicodedata
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from journey_engine.transport_site_review import registry_transport_inventory, learning_batch
from source_registry import SOURCES
from public_apis import PublicProvider
from hdvia_automation_control import require

def norm(text):
    return " ".join(unicodedata.normalize("NFC",text).casefold().split())

def build_queue(report):
    sites={s["candidate_id"]:s for s in report["sites"]}
    records=[]
    offset=0
    while offset is not None:
        batch=learning_batch(report,offset=offset,limit=100)
        records.extend(batch["records"])
        offset=batch["next_offset"]
    require(len(records)==report["task_count"],"incomplete B05 handoff")
    queue=[]
    for record in records:
        site=sites[record["site_key"]]
        label=record["entity"]
        ready=(record["research_field"]=="IDENTITY"
               and site["facility_type_hint"]=="BUS_TERMINAL"
               and isinstance(label,str) and re.fullmatch(r"Bến xe [\wÀ-ỹ .()–-]{1,100}",label,re.IGNORECASE)
               and not re.search(r"quân|quốc phòng|công an|biên phòng|an ninh",label,re.IGNORECASE))
        queue.append({"work_id":hashlib.sha256(record["candidate_id"].encode()).hexdigest(),
                      "field":record["research_field"],
                      "state":"READY_PUBLIC_NAME_REVIEW" if ready else "HELD_SCOPE_OR_EXECUTOR",
                      **({"public_name":label} if ready else {}),
                      "claim_verified":False,"publication_authorized":False})
    require(len({x["work_id"] for x in queue})==len(queue),"duplicate B05 tasks")
    return queue

def execute(queue,fetch,limit=2):
    require(type(limit) is int and 1<=limit<=2,"B05 request cap")
    rows=[]
    for task in [x for x in queue if x["state"]=="READY_PUBLIC_NAME_REVIEW"][:limit]:
        result=fetch(task["public_name"])
        data=result.get("data")
        query=data.get("query") if isinstance(data,dict) else None
        matches=query.get("search") if isinstance(query,dict) else None
        ids=[]
        if result.get("ok") is True and isinstance(matches,list):
            for m in matches[:3]:
                if (isinstance(m,dict) and isinstance(m.get("title"),str)
                        and norm(m["title"])==norm(task["public_name"])
                        and type(m.get("pageid")) is int and 0<m["pageid"]<10**16):
                    if m["pageid"] not in ids: ids.append(m["pageid"])
        rows.append({"work_id":task["work_id"],"source":"wikipedia",
                     "status":"EXACT_TITLE_REFERENCE_CANDIDATE" if ids else
                              "NO_EXACT_TITLE" if result.get("ok") is True and isinstance(matches,list) else "SOURCE_UNAVAILABLE",
                     "reference_ids":ids,
                     "http_attempts":result.get("attempts"),
                     "identity_verified":False,"claim_verified":False,"publication_authorized":False})
        if result.get("ok") is not True:
            break
    return rows


def restore_results(queue, previous):
    require(isinstance(previous,dict)
            and previous.get("policy")=="B05_PUBLIC_NAME_HANDOFF_QA"
            and previous.get("production_ready") is False
            and previous.get("identity_verified")==previous.get("published_claims")==0
            and previous.get("external_ai_calls")==previous.get("production_writes")==0,
            "invalid previous B05 checkpoint")
    require(previous.get("queue")==queue and previous.get("inventory_tasks")==len(queue),
            "B05 inventory changed; review migration required")
    prior=previous.get("results")
    eligible={r["work_id"] for r in queue if r["state"]=="READY_PUBLIC_NAME_REVIEW"}
    require(isinstance(prior,list) and len(prior)<=len(eligible),"invalid B05 result count")
    seen=set()
    for row in prior:
        require(isinstance(row,dict)
                and set(row)=={"work_id","source","status","reference_ids","http_attempts",
                              "identity_verified","claim_verified","publication_authorized"}
                and row["work_id"] in eligible and row["work_id"] not in seen
                and row["source"]=="wikipedia"
                and row["status"] in {"EXACT_TITLE_REFERENCE_CANDIDATE","NO_EXACT_TITLE","SOURCE_UNAVAILABLE"}
                and row["identity_verified"] is row["claim_verified"] is row["publication_authorized"] is False
                and row["http_attempts"]==1
                and isinstance(row["reference_ids"],list) and len(row["reference_ids"])<=3
                and all(type(x) is int and 0<x<10**16 for x in row["reference_ids"])
                and len(set(row["reference_ids"]))==len(row["reference_ids"])
                and bool(row["reference_ids"])==(row["status"]=="EXACT_TITLE_REFERENCE_CANDIDATE"),
                "invalid previous B05 result")
        seen.add(row["work_id"])
    return list(prior)


def main():
    require(os.getenv("GITHUB_ACTIONS")=="true" and os.getenv("HDVIA_QA_B05_HANDOFF")=="1",
            "isolated CI only")
    report=registry_transport_inventory()
    queue=build_queue(report)
    require(any(t["state"]=="READY_PUBLIC_NAME_REVIEW" for t in queue),"no eligible public name task")
    # Deterministic mock establishes exact-title filtering and the call cap.
    mock=execute(queue,lambda name:{"ok":True,"data":{"query":{"search":[
        {"title":name,"pageid":1},{"title":name+" khác","pageid":2}]}}})
    assert mock and all(x["reference_ids"]==[1] for x in mock)
    source=SOURCES["wikipedia"]
    require(source["policy"]=="ALLOWED_AUTO" and not source.get("requires_key")
            and source["base_url"]=="https://vi.wikipedia.org/w/api.php","source policy")
    provider=PublicProvider("wikipedia","https://vi.wikipedia.org",source["attribution"])
    calls=[]
    def fetch(name):
        require(len(calls)<2,"B05 call budget exceeded")
        calls.append(1)
        return provider.get("/w/api.php",{"action":"query","list":"search","srsearch":name,
                            "srlimit":3,"format":"json"},timeout=8,max_attempts=1,follow_redirects=False)
    prior_path=Path(os.environ.get("HDVIA_QA_B05_PREVIOUS","restored-b05/b05-public-name-handoff.json"))
    require(prior_path.is_file() and prior_path.stat().st_size<=1048576,"prior B05 checkpoint required")
    prior=restore_results(queue,json.loads(prior_path.read_text(encoding="utf-8")))
    completed={r["work_id"] for r in prior}
    pending=[t for t in queue if t["work_id"] not in completed]
    # An unavailable provider is held for explicit recovery, not retried.
    rows=[] if any(r["status"]=="SOURCE_UNAVAILABLE" for r in prior) else execute(pending,fetch)
    all_results=prior+rows
    counts=Counter(t["state"] for t in queue)
    ready_remaining=sum(t["state"]=="READY_PUBLIC_NAME_REVIEW" and t["work_id"] not in {r["work_id"] for r in all_results} for t in queue)
    # Verify replay selection cannot resubmit an already attempted task.
    require(len({r["work_id"] for r in all_results})==len(all_results),"duplicate B05 attempt")

    result={"policy":"B05_PUBLIC_NAME_HANDOFF_QA","inventory_tasks":len(queue),
            "states":dict(counts),"attempted_tasks":len(all_results),"new_attempts":len(rows),"prior_attempts":len(prior),
            "source_calls":len(calls),"ready_remaining":ready_remaining,
            "reference_candidates":sum(bool(r["reference_ids"]) for r in all_results),
            "identity_verified":0,"published_claims":0,"external_ai_calls":0,
            "production_writes":0,"queue":queue,"results":all_results,
            "remaining_tasks":len(queue)-len(all_results),"production_ready":False}
    out=Path("qa-results/b05-public-name-handoff.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k not in {"queue","results"}},ensure_ascii=False))
if __name__=="__main__":
    main()
