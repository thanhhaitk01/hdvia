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
        # Only use explicit journey context; the warehouse may contain
        # destinations outside the current itinerary.
        places = []
        for place in (context.get("places") or []):
            name = (place.get("name") or place.get("place")) if isinstance(place, dict) else place
            if isinstance(name, str) and name.strip() and name.strip() not in places:
                places.append(name.strip())
        title = str(context.get("title") or "").strip()
        scope = " – ".join(places) or title

        risk_rows = [item for item in (context.get("risks") or []) if isinstance(item, dict)]
        risk_map = context.get("risk_map")
        if isinstance(risk_map, dict):
            for place, item in risk_map.items():
                if isinstance(item, dict):
                    risk_rows.append({**item, "place": place})
        risks = []
        for item in risk_rows:
            level = str(item.get("level") or item.get("risk_level") or "").upper()
            if level in ("HIGH", "MEDIUM"):
                label = f"{item.get('place') or 'Điểm chưa xác định'}: {'cao' if level == 'HIGH' else 'trung bình'}"
                if label not in risks:
                    risks.append(label)

        recommendations: List[str] = []
        if risks:
            recommendations.append("Ưu tiên các điểm có rủi ro: " + "; ".join(risks) + ". Chuẩn bị phương án dự phòng trước khi khởi hành.")
        else:
            recommendations.append("Kiểm tra dự báo thời tiết và cảnh báo mới nhất tại từng điểm; chưa đủ căn cứ để khẳng định an toàn.")
        if scope:
            recommendations.append("Đối chiếu thời gian di chuyển, giờ mở cửa, thời gian dự phòng và nhu cầu khách tại từng chặng.")
            recommendations.append("Chuẩn bị nội dung thuyết minh theo từng điểm và xác nhận dịch vụ trước chuyến đi.")
        else:
            recommendations.append("Nhập tên điểm đến hoặc lịch trình để được hỗ trợ cụ thể.")

        if scope:
            answer = f"Đối với hành trình {scope}, các việc cần kiểm tra và chuẩn bị gồm: " + " ".join(recommendations)
            if q:
                answer += " Đây là hướng dẫn chuẩn bị dựa trên ngữ cảnh hiện có; câu hỏi chuyên sâu cần dữ liệu phù hợp đã xác minh."
        else:
            answer = "Chưa có điểm đến cụ thể trong ngữ cảnh hành trình. " + " ".join(recommendations)
        return {
            "ok": True,
            "engine": "HDVIA AI Copilot",
            "version": self.VERSION,
            "answer": answer,
            "context": {"journey_loaded": bool(context), "risk_count": len(risks), "user_role": user.get("role"), "data_core_linked": bool(data_context), "data_core_counts": linked_counts},
            "risk_summary": risks,
            "recommendations": recommendations,
            "next_actions": ["Xem lại cảnh báo", "Kiểm tra Plan B", "Đối chiếu tri thức và kinh nghiệm HDV"] if context else ["Nhập hành trình để bắt đầu"],
            "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
