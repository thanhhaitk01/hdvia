"""HDVIA Development Brain 1.0.

Turns observed system signals into governed development goals. This is not model
retraining: it evaluates capability health, identifies gaps, prioritizes the
next improvement, and produces an auditable development plan.
"""
from __future__ import annotations
from datetime import datetime, timezone
import math
from typing import Any, Dict, Iterable

VERSION = "1.0"

AREAS = (
    "REASONING",
    "LEARNING",
    "KNOWLEDGE",
    "SKILLS",
    "COMMUNICATION",
    "EVIDENCE",
    "MEDIA_TRUTH",
    "JOURNEY",
)

class DevelopmentBrain:
    VERSION = VERSION

    def assess(self, signals: Iterable[Dict[str, Any]] = ()) -> Dict[str, Any]:
        rows = list(signals or [])
        scores = {area: 0.0 for area in AREAS}
        counts = {area: 0 for area in AREAS}
        for row in rows:
            if not isinstance(row, dict):
                continue
            area = str(row.get("area", "")).upper()
            if area not in scores:
                continue
            raw = row.get("score")
            if type(raw) not in (int, float) or not math.isfinite(raw) or not 0 <= raw <= 1:
                continue
            score = float(raw)
            scores[area] += score
            counts[area] += 1
        # Unobserved capabilities are unknown, not zero-scored failures.
        normalized = {area: (round(scores[area] / counts[area], 3) if counts[area] else None) for area in AREAS}
        measured = [area for area in AREAS if counts[area] > 0]
        weakest = sorted(measured, key=lambda area: (normalized[area], area))[:3]
        overall = round(sum(normalized[area] for area in measured) / len(measured), 3) if measured else 0.0
        return {
            "version": VERSION,
            "areas": normalized,
            "observations": counts,
            "weakest_areas": weakest,
            "unobserved_areas": [area for area in AREAS if not counts[area]],
            "all_areas_observed": len(measured) == len(AREAS),
            "overall": overall,
            "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        }

    def plan(self, assessment: Dict[str, Any]) -> Dict[str, Any]:
        weakest = list(assessment.get("weakest_areas") or [])
        goals = []
        for area in weakest:
            action = {
                "REASONING": "Tăng kiểm tra suy luận đa bước và phát hiện mâu thuẫn.",
                "LEARNING": "Tăng nhiệm vụ học có kiểm chứng và theo dõi việc đóng khoảng trống.",
                "KNOWLEDGE": "Ưu tiên mở rộng tri thức còn thiếu và dữ liệu đã cũ.",
                "SKILLS": "Tạo bài thực hành cho kỹ năng còn yếu và đánh giá lại kết quả.",
                "COMMUNICATION": "Tinh chỉnh cách trả lời theo ngôn ngữ, đối tượng và ngữ cảnh.",
                "EVIDENCE": "Tăng yêu cầu đối chiếu nguồn độc lập trước khi công bố.",
                "MEDIA_TRUTH": "Ưu tiên xác minh thực thể và pixel trước khi hiển thị ảnh đại diện.",
                "JOURNEY": "Kiểm tra hành trình nhiều ngày, thời tiết, tuyến, rủi ro và phương án dự phòng.",
            }[area]
            goals.append({"area": area, "priority": "HIGH", "action": action})
        return {
            "version": VERSION,
            "cycle": "ASSESS → GAP → GOAL → PRACTICE → EVALUATE → IMPROVE",
            "goals": goals,
            "next_cycle": "EVALUATE",
            "model_retraining": False,
        }

    def health(self, assessment: Dict[str, Any] | None = None) -> Dict[str, Any]:
        a = assessment or self.assess()
        return {
            "status": "OBSERVATIONS_PRESENT" if any(a.get("observations", {}).values()) else "NOT_OBSERVED",
            "runtime_verified": False,
            "unobserved_areas": a.get("unobserved_areas", list(AREAS)),
            "version": VERSION,
            "overall": a.get("overall", 0.0),
            "weakest_areas": a.get("weakest_areas", []),
            "continuous": True,
        }
