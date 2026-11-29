"""Bounded scheduled self-healing sync for HDVIA destination knowledge references."""
from __future__ import annotations
import argparse, json, os
from datetime import datetime, timezone
from pathlib import Path
from destination_catalog import DESTINATIONS
from open_data_agent import DEFAULT_TARGETS
from smart_knowledge_acquisition import SmartKnowledgeAcquirer
from knowledge_quality import assess

OUT = Path(__file__).resolve().parent / "data" / "warehouse" / "smart_knowledge_cache.json"
STATE = Path(__file__).resolve().parent / "data" / "acquisition" / "smart_sync_state.json"

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def targets():
    out=[]; seen=set()
    for item in list(DESTINATIONS) + [{"name":x} for x in DEFAULT_TARGETS]:
        name=str(item.get("name") or "").strip()
        key=" ".join(name.lower().split())
        if name and key not in seen:
            seen.add(key); out.append(name)
    return out

def _catalog_index():
    return {" ".join(str(x.get("name") or "").lower().split()): x for x in DESTINATIONS if x.get("name")}

def _catalog_profile(name, item, error=None):
    source="HDVIA Curated Destination Catalog"
    coords={"lat":item.get("lat"),"lon":item.get("lon")} if item.get("lat") is not None and item.get("lon") is not None else None
    blocks=[{"domain":d,"title":item.get("name") or name,"language":"vi","extract":str(item.get(d)),"source":source} for d in ("history","culture","food","tourism") if item.get(d)]
    p={
        "name":name,"canonical_name":item.get("name") or name,
        "entity_resolution":{"input":name,"normalized":name.lower(),"canonical_name":item.get("name") or name,"confidence":"HIGH","resolved_by":"hdvia_curated_catalog","wikidata":None,"queries":[]},
        "coordinates":coords,
        "wikipedia":{"vi_extract":str(item.get("overview") or ""),"en_extract":""},
        "knowledge_blocks":blocks,"related_entities":[],"web_sources":[],"osm":{"results":[]},"representative_image":None,
        "source_count":1,"sources":[source],"confidence":"MEDIUM",
        "source_assessments":[assess({"source":source,"source_type":"official"},[source])],
        "status":"REFERENCE","research_depth":"BOUNDED","domains_researched":["history","culture","food","tourism"],
        "acquired_at":now(),"acquirer_version":"2.0.0-fallback","fallback":True,
    }
    if error: p["acquisition_error"]=error
    return p

def _safe_acquire(acq,name,catalog):
    item=catalog.get(" ".join(name.lower().split()))
    try:
        r=acq.acquire(name,domains=["history","culture","food","tourism"])
        if r.get("ok") and isinstance(r.get("profile"),dict):
            p=r["profile"]
            if not p.get("coordinates") and item and item.get("lat") is not None and item.get("lon") is not None:
                p["coordinates"]={"lat":item["lat"],"lon":item["lon"]}
                p["coordinate_source"]="HDVIA Curated Destination Catalog fallback"
            return p,None
        err=str(r.get("error") or "acquisition_returned_not_ok")
    except Exception as exc:
        err=f"{type(exc).__name__}: {exc}"
    if item: return _catalog_profile(name,item,err),err
    return None,err

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--limit",type=int,default=int(os.getenv("HDVIA_SMART_SYNC_BATCH","12")))
    args=ap.parse_args()
    all_targets=targets(); limit=max(1,min(args.limit,len(all_targets)))
    state={}
    if STATE.exists():
        try: state=json.loads(STATE.read_text(encoding="utf-8"))
        except Exception: state={}
    cursor=int(state.get("cursor",0))%len(all_targets)
    batch=[all_targets[(cursor+i)%len(all_targets)] for i in range(limit)]
    existing={}
    if OUT.exists():
        try: existing=json.loads(OUT.read_text(encoding="utf-8"))
        except Exception: existing={}
    profiles=existing.get("profiles",{}) if isinstance(existing,dict) else {}
    acq=SmartKnowledgeAcquirer(); catalog=_catalog_index()
    stats={"requested":len(batch),"ok":0,"errors":0,"fallback":0,"cursor":cursor,"next_cursor":(cursor+len(batch))%len(all_targets),"targets":batch,"error_details":[]}
    for name in batch:
        profile,error=_safe_acquire(acq,name,catalog); key=" ".join(name.lower().split())
        if profile:
            profiles[key]=profile; stats["ok"]+=1
            if profile.get("fallback"): stats["fallback"]+=1
            if error: stats["error_details"].append({"target":name,"error":error,"recovered":True})
        else:
            stats["errors"]+=1; stats["error_details"].append({"target":name,"error":error or "unknown_error","recovered":False})
    payload={"version":"2.0.0","updated_at":now(),"profiles":profiles,"last_run":stats,"publication_policy":"REFERENCE_ONLY","target_count":len(all_targets)}
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    STATE.parent.mkdir(parents=True,exist_ok=True); STATE.write_text(json.dumps({"version":"1.0.0","cursor":stats["next_cursor"],"updated_at":now(),"target_count":len(all_targets)},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(stats,ensure_ascii=False))

if __name__=="__main__": main()
