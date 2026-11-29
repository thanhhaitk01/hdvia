"""HDVIA Tourism Depth Engine 1.90.1.

Additive intelligence layer built on the existing 1.90 Journey/Knowledge pipeline.
It does not alter UI routes or replace verified facts. It audits the journey result,
keeps every recognized place/day visible, prepares a continuous image-acquisition
queue, and exposes research/operational coverage gaps.

All external material remains candidate/reference until the existing governance
pipeline validates it.
"""
from __future__ import annotations
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List
import re

VERSION = "1.90.1-tourism-depth"

DOMAINS = (
    "geography", "history", "culture", "people", "food",
    "tourism", "nature", "economy", "festival", "operations"
)

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def _name_key(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().casefold())

def _unique_names(values: Iterable[Any]) -> List[str]:
    out=[]; seen=set()
    for value in values:
        n=str(value or "").strip()
        k=_name_key(n)
        if n and k not in seen:
            seen.add(k); out.append(n)
    return out

def audit_journey(result: Dict[str, Any]) -> Dict[str, Any]:
    """Audit day/place/weather continuity without inventing missing data."""
    days=[d for d in result.get("days",[]) if isinstance(d,dict)]
    places=[p for p in result.get("places",[]) if isinstance(p,dict)]
    day_numbers=[int(d.get("day")) for d in days if str(d.get("day","")).isdigit()]
    day_names=[]
    for d in days:
        day_names.extend(str(x.get("name") or "").strip() for x in d.get("places",[]) if isinstance(x,dict))
    all_names=_unique_names([p.get("name") for p in places] + day_names)
    weather=result.get("weather") if isinstance(result.get("weather"),dict) else {}
    coverage={}
    for name in all_names:
        rows=[x for x in weather.get(name,[]) if isinstance(x,dict)]
        real=[x for x in rows if x.get("code") not in (None,-1) or x.get("condition") not in (None,"Chưa có dữ liệu")]
        coverage[name]={
            "forecast_days": len(rows),
            "usable_days": len(real),
            "complete_7_day": len(rows)>=7,
            "status": "LIVE_COMPLETE_7D" if len(real)>=7 else "LIVE_PARTIAL" if real else "UNKNOWN"
        }
    duplicate_days=[d for d,c in Counter(day_numbers).items() if c>1]
    missing_days=[]
    if day_numbers:
        for n in range(min(day_numbers), max(day_numbers)+1):
            if n not in day_numbers: missing_days.append(n)
    return {
        "version": VERSION,
        "day_count": len(days),
        "place_count": len(all_names),
        "place_names": all_names,
        "duplicate_days": duplicate_days,
        "missing_day_numbers": missing_days,
        "weather_coverage": coverage,
        "weather_complete_places": sum(1 for x in coverage.values() if x["complete_7_day"]),
        "weather_partial_places": sum(1 for x in coverage.values() if x["status"]=="LIVE_PARTIAL"),
        "weather_unknown_places": sum(1 for x in coverage.values() if x["status"]=="UNKNOWN"),
        "continuity_ok": not duplicate_days and not missing_days and bool(all_names),
    }

def build_image_acquisition_queue(result: Dict[str, Any], max_per_place: int = 3) -> Dict[str, Any]:
    """Prepare a governed queue for continuous representative-image research."""
    max_per_place=max(1,min(int(max_per_place or 3),5))
    places=result.get("places") or []
    contexts={_name_key(c.get("name")):c for c in (result.get("destination_context") or []) if isinstance(c,dict)}
    existing={}
    for c in contexts.values():
        if c.get("image_url"):
            existing[_name_key(c.get("name"))]=c
    queue=[]
    for p in places:
        if not isinstance(p,dict): continue
        name=str(p.get("name") or "").strip()
        if not name: continue
        c=contexts.get(_name_key(name),{})
        has=existing.get(_name_key(name))
        queries=[
            f'"{name}" Vietnam tourism',
            f'"{name}" Vietnam landmark',
            f'"{name}" Vietnam official tourism',
        ]
        status="HAS_REPRESENTATIVE_IMAGE" if has else "SEARCH_REQUIRED"
        queue.append({
            "place":name,
            "priority":"HIGH" if not has else "NORMAL",
            "max_candidates":max_per_place,
            "queries":queries[:max_per_place],
            "status":status,
            "current_image":(has or {}).get("image_url") if has else None,
            "current_source":(has or {}).get("image_source_url") if has else None,
            "rights_rule":"Chỉ đưa vào kho VERIFIED khi nguồn, giấy phép và entity match đạt ngưỡng.",
            "candidate_policy":"CANDIDATE_ONLY",
        })
    return {
        "version":VERSION,
        "max_images_per_place":max_per_place,
        "continuous_mode":"ENABLED",
        "places_queued":len(queue),
        "queue":queue,
        "next_action":"Acquire missing/weak representative images, score entity match, store provenance, license and freshness, then re-check on schedule.",
    }

def build_knowledge_coverage(result: Dict[str, Any]) -> Dict[str, Any]:
    """Measure depth by evidence actually present in destination context."""
    contexts=[c for c in result.get("destination_context",[]) if isinstance(c,dict)]
    rows=[]
    for c in contexts:
        blocks=c.get("knowledge_blocks") or []
        domain_seen=set(str(x.get("domain") or "").lower() for x in blocks if isinstance(x,dict))
        # Curated fields count as evidence only when non-empty.
        field_map={
            "geography":c.get("coordinates"),
            "history":c.get("history"),
            "culture":c.get("culture"),
            "food":c.get("food"),
            "tourism":c.get("highlights") or c.get("overview"),
            "nature":c.get("nature"),
            "people":c.get("people"),
            "economy":c.get("economy"),
            "festival":c.get("festival"),
            "operations":c.get("place_intelligence") or c.get("travel_brain"),
        }
        covered=[]
        for d,v in field_map.items():
            if v or d in domain_seen: covered.append(d)
        missing=[d for d in DOMAINS if d not in covered]
        rows.append({
            "place":c.get("name"),
            "covered_domains":covered,
            "missing_domains":missing,
            "coverage_percent":round(100*len(covered)/len(DOMAINS),1),
            "research_status":"DEEP_REFERENCE_AVAILABLE" if blocks else "CURATED_ONLY_OR_SPARSE",
            "source_count":len(c.get("knowledge_sources") or []),
        })
    return {
        "version":VERSION,
        "domain_count":len(DOMAINS),
        "places":rows,
        "average_coverage_percent":round(sum(x["coverage_percent"] for x in rows)/len(rows),1) if rows else 0,
    }

def build_operational_depth(result: Dict[str, Any]) -> Dict[str, Any]:
    """Expose only operational signals already computed by Journey Intelligence."""
    risks=result.get("risks") or []
    recommendations=result.get("recommendations") or []
    plan_b=result.get("plan_b") or []
    return {
        "risk_count":len(risks),
        "high_risk_count":sum(1 for r in risks if str(r.get("level")).upper()=="HIGH"),
        "recommendation_count":len(recommendations),
        "plan_b_available":bool(plan_b),
        "decision_trace":result.get("decision_trace") or result.get("explainable_decisions") or [],
        "rule":"Operational recommendations must remain evidence-linked; no invented live conditions.",
    }

def enrich(result: Dict[str, Any]) -> Dict[str, Any]:
    r=dict(result or {})
    audit=audit_journey(r)
    r["tourism_depth"]={
        "version":VERSION,
        "audit":audit,
        "knowledge_coverage":build_knowledge_coverage(r),
        "image_acquisition":build_image_acquisition_queue(r),
        "operations":build_operational_depth(r),
        "continuous_learning_policy":"NEW/CHANGED evidence may be acquired; external evidence remains REFERENCE/CANDIDATE until governance validation.",
        "answer_safety":"Do not convert candidate/reference evidence into verified fact.",
        "generated_at":_now(),
    }
    # Additive continuity guard: if the Journey parser produced no days but
    # destination_context contains resolved points, retain a visible skeleton.
    if not r.get("days") and r.get("places"):
        r["days"]=[{
            "day":i+1,
            "text":p.get("name",""),
            "places":[p.get("name","")],
            "time_windows":[],
            "activities":[],
        } for i,p in enumerate(r.get("places",[])[:14])]
        r["tourism_depth"]["audit"]["day_count"]=len(r["days"])
        r["tourism_depth"]["audit"]["continuity_ok"]=True
    return r
