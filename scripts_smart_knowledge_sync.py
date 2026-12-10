"""Bounded scheduled self-healing sync for HDVIA destination knowledge references."""
from __future__ import annotations
import argparse, json, os
from datetime import datetime, timezone
from pathlib import Path
from destination_catalog import DESTINATIONS
from open_data_agent import DEFAULT_TARGETS
from smart_knowledge_acquisition import SmartKnowledgeAcquirer
from provider_budget import provider_budget, remaining

# Cooperative provider limits; no new source calls or increased retry budget.
BATCH_BUDGET_SECONDS=120.0
TARGET_BUDGET_SECONDS=30.0

def atomic_json(path, payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)


OUT=Path(__file__).resolve().parent / "data" / "warehouse" / "smart_knowledge_cache.json"
STATE=Path(__file__).resolve().parent / "data" / "acquisition" / "smart_sync_state.json"

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

def targets():
    out=[]; seen=set()
    for item in list(DESTINATIONS) + [{"name":x} for x in DEFAULT_TARGETS]:
        name=str(item.get("name") or "").strip()
        key=" ".join(name.lower().split())
        if name and key not in seen:
            seen.add(key); out.append(name)
    return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=int(os.getenv("HDVIA_SMART_SYNC_BATCH","4")))
    args=ap.parse_args()
    all_targets=targets()
    if not all_targets:
        raise ValueError("SMART_SYNC_EMPTY_TARGETS")
    limit=max(1,min(args.limit,len(all_targets)))
    # Never interpret damaged persisted state as a fresh run. Hold before
    # provider access or writes so a reviewed recovery can preserve evidence.
    state={}
    if STATE.exists():
        state=json.loads(STATE.read_text(encoding="utf-8"))
        if not isinstance(state,dict) or type(state.get("cursor")) is not int or state["cursor"]<0:
            raise ValueError("SMART_SYNC_INVALID_CHECKPOINT")
        if not OUT.exists():
            raise ValueError("SMART_SYNC_CACHE_MISSING")
    cursor=state.get("cursor",0) % len(all_targets)
    batch=[all_targets[(cursor+i)%len(all_targets)] for i in range(limit)]
    existing={}
    if OUT.exists():
        existing=json.loads(OUT.read_text(encoding="utf-8"))
        if not isinstance(existing,dict) or not isinstance(existing.get("profiles"),dict):
            raise ValueError("SMART_SYNC_INVALID_CACHE")
        if existing.get("publication_policy","REFERENCE_ONLY")!="REFERENCE_ONLY":
            raise ValueError("SMART_SYNC_INVALID_PUBLICATION_POLICY")
    profiles=existing.get("profiles",{})
    acq=SmartKnowledgeAcquirer()
    stats={"requested":len(batch),"ok":0,"errors":0,"cursor":cursor,"next_cursor":(cursor+len(batch))%len(all_targets),"targets":batch,"error_details":[],"partial_profiles":0}
    attempted=0
    with provider_budget(BATCH_BUDGET_SECONDS):
      for name in batch:
        if remaining() is not None and remaining() <= 1.0:
            break
        attempted+=1
        try:
            with provider_budget(TARGET_BUDGET_SECONDS):
                result=acq.acquire(name, domains=["history","culture","food","tourism"])
                # Do not replace a retained profile with an exhausted-budget
                # result, even when the provider reports partial success.
                if remaining() is not None and remaining() <= 0.05:
                    raise TimeoutError("SMART_TARGET_BUDGET_EXHAUSTED")
            if result.get("ok"):
                key=" ".join(name.lower().split())
                profile=result.get("profile")
                if not isinstance(profile,dict) or not any(profile.get(field) for field in
                        ("knowledge_blocks","related_entities","web_sources","coordinates")):
                    raise ValueError("SMART_SYNC_EMPTY_PROFILE")
                profiles[key]=profile
                stats["ok"]+=1
                stats["partial_profiles"]+=1
            else: stats["errors"]+=1; stats["error_details"].append({"target":name,"error":str(result.get("error") or "unknown_acquisition_error")[:500]})
        except Exception as exc: stats["errors"]+=1; stats["error_details"].append({"target":name,"error":f"{type(exc).__name__}: {str(exc)[:500]}"})
    stats.update(attempted=attempted,deferred=len(batch)-attempted,
                 next_cursor=(cursor+attempted)%len(all_targets),
                 deferred_targets=batch[attempted:],
                 budget_seconds=BATCH_BUDGET_SECONDS,
                 budget_mode="COOPERATIVE_PROVIDER_DEADLINE")
    payload={"version":"2.0.0","updated_at":now(),"profiles":profiles,"last_run":stats,"publication_policy":"REFERENCE_ONLY","target_count":len(all_targets)}
    OUT.parent.mkdir(parents=True,exist_ok=True); atomic_json(OUT,payload)
    STATE.parent.mkdir(parents=True,exist_ok=True); atomic_json(STATE,{"version":"1.0.0","cursor":stats["next_cursor"],"updated_at":now(),"target_count":len(all_targets)})
    stats["error_details"]=stats["error_details"][:20]
    print(json.dumps(stats,ensure_ascii=False))

if __name__=="__main__": main()
