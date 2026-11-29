"""HDVIA 1.90 Reasoning Engine.

Deterministic orchestration layer: intent -> evidence requirements -> reasoning
steps -> verification boundary. It never fabricates missing facts.
"""
from __future__ import annotations
from typing import Any, Dict, List
import re

class ReasoningEngine:
    VERSION = "1.90"
    TEMPORAL = ("hôm nay","ngày mai","mai","hiện tại","bây giờ","tuần này","tháng này","mưa","bão","gió","nhiệt độ","đóng cửa","mở cửa")
    ROUTE = ("đi từ","tuyến","lộ trình","bao xa","bao nhiêu km","mất bao lâu","ăn trưa","ăn tối")
    SAFETY = ("an toàn","nguy hiểm","rủi ro","bão","gió mạnh","mưa lớn","cảnh báo")
    def analyze(self, query: str, context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        q = str(query or "").strip().lower(); context = context or {}
        intents: List[str] = []
        if any(x in q for x in self.TEMPORAL): intents.append("TEMPORAL")
        if any(x in q for x in self.ROUTE): intents.append("ROUTE")
        if any(x in q for x in self.SAFETY): intents.append("SAFETY")
        if any(x in q for x in ("lịch sử","văn hóa","kiến trúc","thuyết minh","kể cho khách")): intents.append("KNOWLEDGE")
        if any(x in q for x in ("gợi ý","nên","phù hợp","đề xuất","tối ưu")): intents.append("RECOMMENDATION")
        if not intents: intents.append("GENERAL")
        requirements=[]
        if "TEMPORAL" in intents: requirements += ["freshness","effective_time","source_verification"]
        if "ROUTE" in intents: requirements += ["origin","destination","route_distance","route_time"]
        if "SAFETY" in intents: requirements += ["official_alerts","risk_assessment","backup_plan"]
        if "KNOWLEDGE" in intents: requirements += ["stable_facts","source_evidence"]
        if "RECOMMENDATION" in intents: requirements += ["constraints","alternatives","tradeoffs"]
        return {"version":self.VERSION,"query":query,"intents":list(dict.fromkeys(intents)),"requirements":list(dict.fromkeys(requirements)),"reasoning_order":["understand","resolve_entities","collect_evidence","compare","assess_uncertainty","decide","answer"],"context_used":sorted(context.keys())}
