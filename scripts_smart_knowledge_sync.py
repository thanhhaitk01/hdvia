"""Bounded scheduled self-healing sync for HDVIA destination knowledge references."""
from __future__ import annotations
import argparse, json, os
from datetime import datetime, timezone
from pathlib import Path
from destination_catalog import DESTINATIONS
from open_data_agent import DEFAULT_TARGETS
from smart_knowledge_acquisition import SmartKnowledgeAcquirer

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


def profile_evidence_score(profile):
    """Rank a profile by usable, source-backed coverage without trusting timestamps."""
    if not isinstance(profile, dict):
        return 0
    sources = profile.get("sources") or []
    blocks = profile.get("knowledge_blocks") or []
    related = profile.get("related_entities") or []
    web = profile.get("web_sources") or []
    osm = (profile.get("osm") or {}).get("results") or []
    image = profile.get("representative_image") or {}
    confidence = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}.get(str(profile.get("confidence") or "").upper(), 0)
    return (
        len(sources) * 3 + len(blocks) * 2 + len(related) +
        len(web) + len(osm) + int(bool(image.get("ok"))) * 2 + confidence
    )


def profile_has_evidence(profile):
    if not isinstance(profile, dict):
        return False
    return bool(
        profile.get("knowledge_blocks") or profile.get("related_entities") or
        profile.get("web_sources") or (profile.get("osm") or {}).get("results") or
        (profile.get("representative_image") or {}).get("ok")
    )


def should_replace_profile(existing, incoming):
    """Never replace a richer reference profile with empty or weaker evidence."""
    if not profile_has_evidence(incoming):
        return False
    if not isinstance(existing, dict) or not profile_has_evidence(existing):
        return True
    old_status = str(existing.get("status") or "").upper()
    new_status = str(incoming.get("status") or "").upper()
    if old_status == "REFERENCE" and new_status == "CANDIDATE":
        return False
    return profile_evidence_score(incoming) >= profile_evidence_score(existing)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=int(os.getenv("HDVIA_SMART_SYNC_BATCH","4")))
    args=ap.parse_args()
    all_targets=targets(); limit=max(1,min(args.limit,len(all_targets)))
    state={}
    if STATE.exists():
        try: state=json.loads(STATE.read_text(encoding="utf-8"))
        except Exception: state={}
    cursor=int(state.get("cursor",0)) % len(all_targets)
    batch=[all_targets[(cursor+i)%len(all_targets)] for i in range(limit)]
    existing={}
    if OUT.exists():
        try: existing=json.loads(OUT.read_text(encoding="utf-8"))
        except Exception: existing={}
    profiles=existing.get("profiles",{}) if isinstance(existing,dict) else {}
    acq=SmartKnowledgeAcquirer()
    stats={"requested":len(batch),"ok":0,"errors":0,"cursor":cursor,"next_cursor":(cursor+len(batch))%len(all_targets),"targets":batch,"error_details":[],"partial_profiles":0,"preserved_existing":0,"degraded_rejected":0}
    for name in batch:
        try:
            result=acq.acquire(name, domains=["history","culture","food","tourism"])
            if not result.get("ok"):
                stats["errors"]+=1
                stats["error_details"].append({"target":name,"error":str(result.get("error") or "unknown_acquisition_error")[:500]})
                continue
            key=" ".join(name.lower().split())
            incoming=result.get("profile") or {}
            if not profile_has_evidence(incoming):
                stats["errors"]+=1
                stats["error_details"].append({"target":name,"error":"no_research_evidence"})
                continue
            existing_profile=profiles.get(key)
            if existing_profile and not should_replace_profile(existing_profile,incoming):
                stats["preserved_existing"]+=1
                stats["degraded_rejected"]+=1
                stats["ok"]+=1
                continue
            profiles[key]=incoming
            stats["ok"]+=1
            stats["partial_profiles"]+=1
        except Exception as exc:
            stats["errors"]+=1
            stats["error_details"].append({"target":name,"error":f"{type(exc).__name__}: {str(exc)[:500]}"})
    payload={"version":"2.0.0","updated_at":now(),"profiles":profiles,"last_run":stats,"publication_policy":"REFERENCE_ONLY","target_count":len(all_targets)}
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
    STATE.parent.mkdir(parents=True,exist_ok=True); STATE.write_text(json.dumps({"version":"1.0.0","cursor":stats["next_cursor"],"updated_at":now(),"target_count":len(all_targets)},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    stats["error_details"]=stats["error_details"][:20]
    print(json.dumps(stats,ensure_ascii=False))
    if stats["errors"]:
        raise SystemExit(2)

if __name__=="__main__": main()
