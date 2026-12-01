"""HDVIA AI Copilot foundation.

Provider-neutral orchestration layer: combines Journey Intelligence, knowledge,
weather/risk context and deterministic recommendations. A future LLM provider can
replace `compose()` without changing the HTTP contract.
"""
from __future__ import annotations
from typing import Any, Dict, List
from datetime import datetime, timezone

class CopilotEngine:
    VERSION = "1.0.0-foundation"

    def compose(self, *, user: Dict[str, Any], journey: Dict[str, Any] | None,
                question: str = "", data_context: Dict[str, Any] | None = None) -> Dict[str, Any]:
        q = (question or "").strip()
        context = journey or {}
        data_context = data_context or context.get("data_context") or {}
        linked_counts = {k: len(v) for k, v in data_context.items() if isinstance(v, list)}
        risks = []
        for item in (context.get("risks") or []):
            if item.get("level") in ("HIGH", "MEDIUM"):
                risks.append(f"{item.get('place')}: {item.get('level')}")
        recommendations: List[str] = []
        weather = context.get("weather") or {}
        route = context.get("route") or context.get("route_decision") or {}
        plan_b = context.get("plan_b") or route.get("plan_b") or route.get("plan_b_selection")
        knowledge = context.get("knowledge") or context.get("knowledge_evidence") or context.get("verified_facts") or []
        decision = "ANSWER"
        if any(str(x).upper().startswith(("SEVERE", "CRITICAL")) for x in (context.get("risk_levels") or [])) or any(str(r.get("level","")).upper().startswith(("SEVERE", "CRITICAL")) for r in (context.get("risks") or []) if isinstance(r, dict)):
            decision = "SAFETY_FIRST"
        elif risks or plan_b:
            decision = "ADJUST_PLAN"
        elif not knowledge and not context.get("evidence"):
            decision = "RESEARCH"
        if decision == "SAFETY_FIRST":
            recommendations.append("Ưu tiên an toàn; không cố giữ lịch trình khi có cảnh báo nghiêm trọng.")
        elif decision == "ADJUST_PLAN":
            recommendations.append("Đối chiếu thời tiết, thời gian di chuyển và phương án dự phòng trước khi chốt lịch.")
        elif decision == "RESEARCH":
            recommendations.append("Bổ sung nguồn/tri thức còn thiếu trước khi khẳng định thông tin.")
        else:
            recommendations.append("Lịch trình hiện đủ dữ liệu để tiếp tục kiểm tra và trả lời.")
        if context:
            recommendations.append("Kiểm tra thời gian di chuyển, buffer và nhu cầu khách trước mỗi chặng.")
        if plan_b:
            recommendations.append("Đã có phương án dự phòng để HDV đối chiếu khi điều kiện thay đổi.")
        if q:
            answer = f"HDVIA đã đưa yêu cầu vào chuỗi quyết định hành trình. {q}"
        else:
            answer = "HDVIA đã tổng hợp hành trình, tri thức, thời tiết, rủi ro, lộ trình và phương án dự phòng."
        return {
            "ok": True,
            "engine": "HDVIA AI Copilot",
            "version": self.VERSION,
            "answer": answer,
            "context": {"journey_loaded": bool(context), "risk_count": len(risks), "user_role": user.get("role"), "data_core_linked": bool(data_context), "data_core_counts": linked_counts},
            "risk_summary": risks,
            "decision": decision,
            "weather_summary": weather,
            "route_summary": route,
            "plan_b": plan_b,
            "knowledge_count": len(knowledge) if isinstance(knowledge, list) else 0,
            "recommendations": recommendations,
            "next_actions": ["Xem lại cảnh báo", "Kiểm tra Plan B", "Đối chiếu tri thức và kinh nghiệm HDV"] if context else ["Nhập hành trình để bắt đầu"],
            "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
