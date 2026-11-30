"""HDVIA 2.4 journey planner contract: route + historical relevance + live checks."""
from __future__ import annotations
from typing import Any, Dict, List
VERSION="2.4.0"
class JourneyIntelligence24:
    VERSION=VERSION
    def plan(self, origin: str, destination: str, days: int, candidates: List[Dict[str,Any]], weather: Dict[str,Any] | None=None, status: Dict[str,Any] | None=None) -> Dict[str,Any]:
        weather=weather or {}; status=status or {}
        scored=[]
        for p in candidates:
            score=0.0
            score += float(p.get("historical_relevance",0))*0.30
            score += float(p.get("route_fit",0))*0.25
            score += float(p.get("visitability",0))*0.20
            score += float(p.get("weather_score",0))*0.15
            score += float(p.get("status_score",0))*0.10
            scored.append({**p,"journey_score":round(score,4)})
        scored.sort(key=lambda x:x["journey_score"], reverse=True)
        return {"version":self.VERSION,"origin":origin,"destination":destination,"days":days,"candidate_count":len(scored),"ranked_stops":scored[:max(days*3,6)],"selection_rule":"Tối ưu giá trị lịch sử + phù hợp tuyến + khả năng tham quan + thời tiết + tình trạng hiện tại; không chốt ngày khởi hành nếu thiếu dữ liệu live bắt buộc.","weather_checked":bool(weather),"status_checked":bool(status)}
