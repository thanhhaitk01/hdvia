"""HDVIA 2.4 unified presentation contract.

One answer frame for Journey AI; specialist engines remain separate behind it.
The view is a projection only: it does not mutate source journey/knowledge data.
"""
from __future__ import annotations
from typing import Any, Dict, List

VERSION = "2.4.2.3"


def _first(items):
    return items[0] if isinstance(items, list) and items else None


def build_unified_view(result: Dict[str, Any] | None, query: str = "") -> Dict[str, Any]:
    r = result if isinstance(result, dict) else {}
    places = [p for p in (r.get("places") or []) if isinstance(p, dict)]
    destination = [d for d in (r.get("destination_context") or []) if isinstance(d, dict)]
    weather = r.get("weather") if isinstance(r.get("weather"), dict) else {}
    risks = [x for x in (r.get("risks") or []) if isinstance(x, dict)]
    live = r.get("live_data_fusion") if isinstance(r.get("live_data_fusion"), dict) else {}
    knowledge = [x for x in (r.get("knowledge_evidence") or r.get("evidence") or []) if isinstance(x, dict)]
    sources = list(dict.fromkeys([str(x) for x in (r.get("sources") or []) if str(x).strip()]))

    entities=[]
    for p in places:
        entities.append({"name":p.get("name"),"type":p.get("entity_type") or p.get("type") or "PLACE",
                         "status":p.get("knowledge_status") or r.get("data_status","UNKNOWN"),
                         "confidence":p.get("knowledge_confidence") or r.get("confidence","UNKNOWN"),
                         "image":p.get("image_url")})
    for d in destination:
        if not any(str(e.get("name")).lower()==str(d.get("name")).lower() for e in entities):
            entities.append({"name":d.get("name"),"type":d.get("type") or "PLACE",
                             "status":d.get("knowledge_status") or "UNKNOWN",
                             "confidence":d.get("knowledge_confidence") or "UNKNOWN",
                             "image":d.get("image_url")})

    weather_cards=[]
    for name, forecast in weather.items():
        if not isinstance(forecast, list): continue
        first=_first(forecast)
        weather_cards.append({"place":name,"forecast_7d":forecast[:7],"today":first or {},
                              "state":"LIVE" if forecast else "UNKNOWN"})

    route = r.get("route") or r.get("route_summary") or r.get("routing") or {}
    if not isinstance(route, dict): route={}
    alerts=[]
    for x in risks[:8]:
        alerts.append({"place":x.get("place") or x.get("name"),"level":x.get("level","UNKNOWN"),
                       "reason":x.get("reason","")})

    recommendation = list(r.get("recommendations") or [])
    if not recommendation:
        recommendation=["Kiểm tra dữ liệu LIVE trước khi chốt lịch trình."]

    return {
        "version":VERSION,"enabled":True,"query":query or r.get("query","") ,
        "answer":r.get("answer") or r.get("summary") or "HDVIA đã phân tích yêu cầu.",
        "intent":r.get("intent") or "GENERAL_QA",
        "confidence":r.get("confidence","UNKNOWN"),"data_state":r.get("data_status","UNKNOWN"),
        "entities":entities,"relationships":r.get("relationships") or [],
        "knowledge":{"status":"VERIFIED" if any(x.get("status") in {"VERIFIED","PROMOTED"} for x in knowledge) else ("REFERENCE" if knowledge else "UNKNOWN"),"evidence":knowledge[:20],"sources":sources[:20]},
        "live":{"enabled":bool(live.get("enabled") or weather_cards),"providers":live.get("providers") or live.get("sources") or [],"weather":weather_cards,"route":route},
        "alerts":alerts,"media":[{"name":e.get("name"),"image_url":e.get("image")} for e in entities if e.get("image")],
        "recommendations":recommendation[:8],
        "unknowns":list(r.get("unknowns") or []),
        "followups":list(r.get("predicted_questions") or [])[:6],
        "trace":{"entity_resolution":r.get("entity_resolution") or r.get("place_resolution"),"capability":r.get("capability_plan") or r.get("capability_profile"),"temporal":r.get("temporal_profile"),"central_nervous_system":r.get("central_nervous_system"),"sources":sources[:20]},
    }
