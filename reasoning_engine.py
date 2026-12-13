"""HDVIA 1.90 Reasoning Engine.

Deterministic orchestration layer: intent -> evidence requirements -> reasoning
steps -> verification boundary. It never fabricates missing facts.
"""
from __future__ import annotations
from typing import Any, Dict, List
import re
import unicodedata


def _has_phrase(text, phrases):
    return any(re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text) for phrase in phrases)


def has_temporal_signal(text):
    q = " ".join(unicodedata.normalize("NFC", str(text or "")).casefold().split())
    # Bare Mai is ambiguous (Mai Châu, Mai Hắc Đế, etc.). Require a time phrase
    # or an action context instead of treating a person/place as a date.
    phrases = tuple(x for x in ReasoningEngine.TEMPORAL if x != "mai")
    return _has_phrase(q, phrases) or bool(re.search(
        r"\b(?:mai\s+(?:đi|đến|về|khởi hành|tham quan|bay|có|làm gì)|(?:sáng|trưa|chiều|tối)\s+mai)\b", q))


class ReasoningEngine:
    VERSION = "1.90"
    TEMPORAL = ("hôm nay","ngày mai","mai","hiện tại","bây giờ","tuần này","tháng này","mưa","bão","gió","nhiệt độ","đóng cửa","mở cửa")
    ROUTE = ("đi từ","tuyến","lộ trình","bao xa","bao nhiêu km","mất bao lâu","ăn trưa","ăn tối")
    SAFETY = ("an toàn","nguy hiểm","rủi ro","bão","gió mạnh","mưa lớn","cảnh báo")
    def analyze(self, query: str, context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        q = " ".join(unicodedata.normalize("NFC", str(query or "")).casefold().split()); context = context or {}
        intents: List[str] = []
        if has_temporal_signal(q): intents.append("TEMPORAL")
        if _has_phrase(q, self.ROUTE): intents.append("ROUTE")
        if _has_phrase(q, self.SAFETY): intents.append("SAFETY")
        if _has_phrase(q, ("lịch sử","văn hóa","kiến trúc","thuyết minh","kể cho khách")): intents.append("KNOWLEDGE")
        if _has_phrase(q, ("gợi ý","nên","phù hợp","đề xuất","tối ưu")): intents.append("RECOMMENDATION")
        if not intents: intents.append("GENERAL")
        requirements=[]
        if "TEMPORAL" in intents: requirements += ["freshness","effective_time","source_verification"]
        if "ROUTE" in intents: requirements += ["origin","destination","route_distance","route_time"]
        if "SAFETY" in intents: requirements += ["official_alerts","risk_assessment","backup_plan"]
        if "KNOWLEDGE" in intents: requirements += ["stable_facts","source_evidence"]
        if "RECOMMENDATION" in intents: requirements += ["constraints","alternatives","tradeoffs"]
        return {"version":self.VERSION,"query":query,"intents":list(dict.fromkeys(intents)),"requirements":list(dict.fromkeys(requirements)),"reasoning_order":["understand","resolve_entities","collect_evidence","compare","assess_uncertainty","decide","answer"],"context_used":sorted(context.keys())}
