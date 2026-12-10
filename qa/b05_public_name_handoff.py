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
    rows=execute(queue,fetch)
    counts=Counter(t["state"] for t in queue)
    result={"policy":"B05_PUBLIC_NAME_HANDOFF_QA","inventory_tasks":len(queue),
            "states":dict(counts),"attempted_tasks":len(rows),"source_calls":len(calls),
            "reference_candidates":sum(bool(r["reference_ids"]) for r in rows),
            "identity_verified":0,"published_claims":0,"external_ai_calls":0,
            "production_writes":0,"queue":queue,"results":rows,
            "remaining_tasks":len(queue)-len(rows),"production_ready":False}
    out=Path("qa-results/b05-public-name-handoff.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k not in {"queue","results"}},ensure_ascii=False))
if __name__=="__main__":
    main()
