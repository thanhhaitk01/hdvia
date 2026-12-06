"""HDVIA AI Copilot foundation.

Provider-neutral orchestration layer: combines Journey Intelligence, knowledge,
weather/risk context and deterministic recommendations. A future LLM provider can
replace compose() without changing the HTTP contract.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List


class CopilotEngine:
    VERSION = "1.0.1-linked-context"

    def compose(
        self,
        *,
        user: Dict[str, Any],
        journey: Dict[str, Any] | None,
        question: str = "",
        data_context: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        q = (question or "").strip()
        context = journey or {}
        data_context = data_context or context.get("data_context") or {}

        linked_counts = {
            key: len(value)
            for key, value in data_context.items()
            if isinstance(value, list)
        }

        # Use only explicit destination records supplied by Data Core. Do not
        # infer a destination from a fuzzy title or an unrelated knowledge row.
        destinations = data_context.get("destinations", [])
        destination_names: List[str] = []
        seen_names = set()
        if isinstance(destinations, list):
            for item in destinations:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or item.get("canonical_name") or "").strip()
                key = name.casefold()
                if name and key not in seen_names:
                    destination_names.append(name)
                    seen_names.add(key)

        # If the linked graph has no destination rows, retain explicitly
        # supplied journey places as context, without claiming Data Core linkage.
        if not destination_names:
            places = context.get("places", [])
            if isinstance(places, list):
                for item in places:
                    name = item.get("name") if isinstance(item, dict) else item
                    name = str(name or "").strip()
                    key = name.casefold()
                    if name and key not in seen_names:
                        destination_names.append(name)
                        seen_names.add(key)

        risks = []
        risk_rows = list(context.get("risks") or [])
        core_risks = data_context.get("weather_risk", [])
        if isinstance(core_risks, list):
            risk_rows.extend(core_risks)
        for item in risk_rows:
            if not isinstance(item, dict):
                continue
            level = str(item.get("level") or item.get("risk_level") or "").upper()
            if level in ("HIGH", "MEDIUM"):
                place = str(item.get("place") or item.get("name") or "").strip()
                risks.append(f"{place}: {level}" if place else level)

        recommendations: List[str] = []
        if destination_names:
            recommendations.append(
                "Đối chiếu dự báo thời tiết mới nhất cho từng điểm trước giờ khởi hành; "
                "không dùng dữ liệu cũ thay cho dự báo trực tiếp."
            )
            recommendations.append(
                "Rà soát thời gian di chuyển, thời gian dự phòng và nhu cầu của đoàn "
                "giữa các chặng."
            )
        else:
            recommendations.append(
                "Chưa có điểm đến được liên kết rõ ràng; cần bổ sung hoặc xác nhận "
                "điểm hành trình trước khi đưa ra tư vấn theo địa điểm."
            )

        if risks:
            recommendations.append(
                "Ưu tiên kiểm tra các điểm có rủi ro và chuẩn bị phương án Plan B."
            )
        elif destination_names:
            recommendations.append(
                "Chỉ kết luận mức độ an toàn sau khi có dữ liệu thời tiết và rủi ro "
                "còn hiệu lực cho từng điểm."
            )

        if context:
            recommendations.append(
                "Kiểm tra lại dịch vụ đã đặt, thời gian đón và yêu cầu đặc thù của khách."
            )

        if destination_names:
            places_text = ", ".join(destination_names[:8])
            answer = (
                f"Dữ liệu hành trình hiện liên kết các điểm: {places_text}. "
                if data_context.get("destinations")
                else f"Các điểm được cung cấp trong hành trình: {places_text}. "
            )
            if q:
                answer += (
                    f"Với yêu cầu “{q}”, hãy rà soát thời tiết từng điểm, thời gian "
                    "di chuyển và phương án dự phòng trước khi khởi hành. "
                    "Các thông tin chưa có bằng chứng cập nhật sẽ cần được kiểm tra, "
                    "không tự suy đoán."
                )
            else:
                answer += (
                    "Cần đối chiếu thời tiết, rủi ro và thời gian di chuyển mới nhất "
                    "trước khi chốt phương án."
                )
        elif q:
            answer = (
                "HDVIA đã nhận yêu cầu nhưng chưa có điểm đến được xác định trong "
                f"dữ liệu liên kết. {q} Cần bổ sung điểm hành trình để tư vấn chính xác."
            )
        else:
            answer = (
                "Chưa có điểm đến được xác định. Hãy cung cấp hành trình để HDVIA "
                "đối chiếu dữ liệu, thời tiết, rủi ro và phương án dự phòng."
            )

        return {
            "ok": True,
            "engine": "HDVIA AI Copilot",
            "version": self.VERSION,
            "answer": answer,
            "context": {
                "journey_loaded": bool(context),
                "risk_count": len(risks),
                "user_role": user.get("role"),
                "data_core_linked": bool(data_context),
                "data_core_counts": linked_counts,
                "destination_names": destination_names,
            },
            "risk_summary": risks,
            "recommendations": recommendations,
            "next_actions": (
                ["Xem lại cảnh báo", "Kiểm tra Plan B", "Đối chiếu tri thức và kinh nghiệm HDV"]
                if context or destination_names
                else ["Nhập hành trình để bắt đầu"]
            ),
            "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
