"""HDVIA 2.4 journey planner contract: route + historical relevance + live checks."""
from __future__ import annotations
from typing import Any, Dict, List

VERSION="2.4.2.3"

class JourneyIntelligence24:
    VERSION=VERSION

    @staticmethod
    def _external_state(payload: Dict[str, Any]) -> str:
        states=[]
        def collect(value):
            if isinstance(value, dict):
                freshness=value.get("freshness") or {}
                state=str(freshness.get("state") or "").upper()
                if state in {"LIVE","CACHE","ERROR","MIXED_CACHE","MIXED_DEGRADED"}:
                    states.append(state)
                for child in value.values():
                    collect(child)
            elif isinstance(value, list):
                for child in value:
                    collect(child)
        collect(payload)
        if not states:
            return "UNKNOWN"
        if all(s == "LIVE" for s in states):
            return "LIVE"
        if all(s == "CACHE" for s in states):
            return "CACHE"
        if all(s == "ERROR" for s in states):
            return "ERROR"
        if "ERROR" in states or "MIXED_DEGRADED" in states:
            return "MIXED_DEGRADED"
        if "CACHE" in states or "MIXED_CACHE" in states:
            return "MIXED_CACHE"
        return "LIVE"

    def plan(
        self,
        origin: str,
        destination: str,
        days: int,
        candidates: List[Dict[str,Any]],
        weather: Dict[str,Any] | None=None,
        status: Dict[str,Any] | None=None,
    ) -> Dict[str,Any]:
        weather=weather or {}
        status=status or {}
        scored=[]
        for p in candidates:
            score=0.0
            score += float(p.get("historical_relevance",0))*0.30
            score += float(p.get("route_fit",0))*0.25
            score += float(p.get("visitability",0))*0.20
            score += float(p.get("weather_score",0))*0.15
            score += float(p.get("status_score",0))*0.10
            scored.append({**p,"journey_score":round(max(0.0,min(1.0,score)),4)})
        scored.sort(key=lambda x:x["journey_score"], reverse=True)
        external_payload={"weather":weather,"status":status}
        external_state=self._external_state(external_payload)
        return {
            "version":self.VERSION,
            "origin":origin,
            "destination":destination,
            "days":days,
            "candidate_count":len(scored),
            "ranked_stops":scored[:max(days*3,6)],
            "selection_rule":"Tối ưu giá trị lịch sử + phù hợp tuyến + khả năng tham quan + thời tiết + tình trạng hiện tại; không chốt ngày khởi hành nếu thiếu dữ liệu live bắt buộc.",
            "weather_checked":bool(weather),
            "status_checked":bool(status),
            "external_data_state":external_state,
            "degraded":external_state in {"ERROR","MIXED_DEGRADED"},
        }
