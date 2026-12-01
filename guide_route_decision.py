"""HDVIA 2.4 route/time decision and bounded route ordering."""
from __future__ import annotations
from itertools import permutations
from math import factorial
from typing import Any, Dict, List


def _score_stop(stop: Dict[str, Any]) -> float:
    priority = float(stop.get("priority", 0) or 0)
    visit = float(stop.get("visit_minutes", 0) or 0)
    weather_penalty = float(stop.get("weather_penalty", 0) or 0)
    risk_penalty = float(stop.get("risk_penalty", 0) or 0)
    return priority * 10.0 - weather_penalty - risk_penalty - max(0.0, visit - 120.0) * 0.1


def optimize_stop_order(
    stops: List[Dict[str, Any]],
    *,
    available_minutes: float | None = None,
    max_permutations: int = 720,
) -> Dict[str, Any]:
    """Choose the best bounded ordering when pairwise travel data is supplied."""
    candidates = [s for s in stops if isinstance(s, dict) and str(s.get("name", "")).strip()]
    if not candidates:
        return {"status": "NO_STOPS", "order": [], "total_minutes": 0, "reason": "Thiếu điểm dừng."}

    def travel(a: Dict[str, Any], b: Dict[str, Any]) -> float:
        target = b.get("name")
        # Accept either direction of a supplied pairwise route. A route may be
        # stored as A -> B or as B <- A; never synthesize missing legs as zero.
        candidates = []
        for mapping in (a.get("travel_to"), a.get("travel_from")):
            if isinstance(mapping, dict):
                candidates.append(mapping.get(target))
        for mapping in (b.get("travel_from"), b.get("travel_to")):
            if isinstance(mapping, dict):
                candidates.append(mapping.get(a.get("name")))
        for value in candidates:
            if isinstance(value, (int, float)) and value >= 0:
                return float(value)
        return float("inf")

    def evaluate(order: List[Dict[str, Any]]) -> tuple[float, float]:
        total = 0.0
        quality = 0.0
        for i, stop in enumerate(order):
            if i:
                leg = travel(order[i - 1], stop)
                if leg == float("inf"):
                    return -float("inf"), float("inf")
                total += leg
            total += float(stop.get("visit_minutes", 0) or 0)
            quality += _score_stop(stop)
        if available_minutes is not None and total > float(available_minutes):
            quality -= (total - float(available_minutes)) * 5.0
        return quality, total

    if len(candidates) <= 8 and factorial(len(candidates)) <= max_permutations:
        best = max(permutations(candidates), key=lambda order: evaluate(list(order)))
        algorithm = "BOUNDED_PERMUTATION"
    else:
        remaining = candidates[:]
        best_list = [remaining.pop(0)]
        while remaining:
            nxt = min(
                remaining,
                key=lambda s: travel(best_list[-1], s) - _score_stop(s) * 0.05,
            )
            best_list.append(nxt)
            remaining.remove(nxt)
        best = tuple(best_list)
        algorithm = "GREEDY_BOUNDED"

    quality, total = evaluate(list(best))
    status = "OPTIMIZED" if total != float("inf") else "ROUTE_DATA_INCOMPLETE"
    return {
        "status": status,
        "order": [s["name"] for s in best],
        "total_minutes": round(total, 1),
        "available_minutes": available_minutes,
        "within_time": (status != "ROUTE_DATA_INCOMPLETE") and (available_minutes is None or total <= float(available_minutes)),
        "score": round(quality, 3),
        "algorithm": algorithm,
    }

def select_concrete_plan_b(
    alternatives: List[Dict[str, Any]],
    *,
    current_name: str = "",
    max_travel_minutes: float | None = None,
    rain_probability: float | None = None,
) -> Dict[str, Any]:
    """Select a concrete alternative instead of returning a generic Plan B sentence."""
    rows = [x for x in alternatives if isinstance(x, dict) and str(x.get("name", "")).strip()]
    if not rows:
        return {"status": "NO_ALTERNATIVE", "reason": "Chưa có điểm thay thế đủ dữ liệu."}
    scored = []
    for row in rows:
        if str(row.get("name")).strip().lower() == current_name.strip().lower():
            continue
        travel = row.get("travel_minutes")
        rain = row.get("rain_probability")
        indoor = bool(row.get("indoor"))
        score = float(row.get("priority", 0) or 0) * 10.0
        if isinstance(travel, (int, float)):
            score -= float(travel)
            if max_travel_minutes is not None and travel > max_travel_minutes:
                score -= (travel - max_travel_minutes) * 5.0
        if rain_probability is not None and isinstance(rain, (int, float)):
            score += max(0.0, float(rain_probability) - float(rain)) * 0.5
        if rain_probability is not None and float(rain_probability) >= 70 and indoor:
            score += 15.0
        scored.append((score, row))
    if not scored:
        return {"status": "NO_ALTERNATIVE", "reason": "Không có điểm thay thế khác điểm hiện tại."}
    _, best = max(scored, key=lambda item: item[0])
    return {
        "status": "PLAN_B_READY",
        "alternative": {
            "name": best.get("name"),
            "travel_minutes": best.get("travel_minutes"),
            "visit_minutes": best.get("visit_minutes"),
            "rain_probability": best.get("rain_probability"),
            "indoor": bool(best.get("indoor")),
            "reason": best.get("reason") or "Phù hợp hơn với điều kiện thời tiết/thời gian hiện tại.",
        },
        "source": "route_decision",
    }


def evaluate_route_time(object_type: str, operational: Dict[str, Any] | None = None,
                        weather: Dict[str, Any] | None = None,
                        guest_profile: Dict[str, Any] | None = None) -> Dict[str, Any]:
    o = operational or {}
    w = weather or {}
    g = guest_profile or {}
    reasons, actions, plan_b = [], [], []
    remaining = o.get("time_remaining_minutes")
    travel = o.get("travel_minutes")
    visit = o.get("visit_minutes")
    buffer = o.get("buffer_minutes", 15)
    if all(isinstance(x, (int, float)) for x in (remaining, travel, visit)):
        total = travel + visit + buffer
        if total > remaining:
            reasons.append("Không đủ quỹ thời gian theo dữ liệu hành trình.")
            actions.append("Rút ngắn thời gian tại điểm hoặc bỏ điểm ít ưu tiên.")
            plan_b.append("Chuyển sang điểm gần hơn hoặc hoạt động ngắn hơn.")
        else:
            reasons.append(f"Quỹ thời gian dự kiến còn đủ: cần khoảng {int(total)} phút, còn {int(remaining)} phút.")
    if isinstance(travel, (int, float)) and travel >= 45 and (g.get("elderly") or g.get("children") or g.get("mobility_limit")):
        actions.append("Kiểm tra điểm nghỉ và khả năng tiếp cận trước đoạn di chuyển dài.")
    plan_b_selection = None
    route_ordering = None
    itinerary_stops = o.get("itinerary_stops") or o.get("stops") or []
    if isinstance(itinerary_stops, list) and len(itinerary_stops) >= 2:
        route_ordering = optimize_stop_order(itinerary_stops, available_minutes=remaining if isinstance(remaining, (int, float)) else None)
    alternatives = o.get("alternatives") or []
    if isinstance(alternatives, list) and alternatives:
        plan_b_selection = select_concrete_plan_b(
            alternatives,
            current_name=str(o.get("current_name") or ""),
            max_travel_minutes=remaining if isinstance(remaining, (int, float)) else None,
            rain_probability=w.get("max_rain_probability"),
        )
        if plan_b_selection.get("status") == "PLAN_B_READY":
            alt = plan_b_selection["alternative"]
            plan_b.append(
                "Đổi sang {} — di chuyển khoảng {} phút; tham quan khoảng {} phút; lý do: {}".format(
                    alt.get("name"),
                    alt.get("travel_minutes", "—"),
                    alt.get("visit_minutes", "—"),
                    alt.get("reason"),
                )
            )
    if (w.get("max_rain_probability") or 0) >= 70:
        actions.append("Tính thời gian trú mưa vào kế hoạch thay vì chỉ tính thời gian tham quan.")
        if not plan_b_selection or plan_b_selection.get("status") != "PLAN_B_READY":
            plan_b.append("Chưa có điểm thay thế đủ dữ liệu; đổi sang điểm trong nhà/ít phụ thuộc thời tiết sau khi xác minh.")
    if o.get("crowd_level") in {"HIGH", "VERY_HIGH"} and isinstance(remaining, (int, float)) and isinstance(travel, (int, float)):
        actions.append("Tính thêm thời gian xếp hàng, tập kết và quay lại xe; không dùng thời gian tham quan danh nghĩa làm thời gian thực tế.")
    if o.get("current_status") in {"CLOSED", "RESTRICTED"}:
        reasons.append("Điểm có trạng thái đóng cửa/hạn chế theo dữ liệu vận hành.")
        plan_b.append("Không đưa điểm vào phương án chính cho đến khi trạng thái được xác minh lại.")
    if g.get("elderly") or g.get("mobility_limit"):
        if isinstance(travel, (int, float)) and travel >= 30:
            actions.append("Đánh giá lại quãng đi bộ thực tế và bố trí điểm nghỉ/điểm đón phù hợp.")
    return {
        "status": "ROUTE_DECISION_READY" if reasons or actions else "ROUTE_NEEDS_CONTEXT",
        "object_type": object_type,
        "assessment": {"reasons": reasons, "estimated_total_minutes": (
            travel + visit + buffer if all(isinstance(x, (int, float)) for x in (travel, visit)) else None)},
        "actions": list(dict.fromkeys(actions)),
        "plan_b": list(dict.fromkeys(plan_b)),
        "plan_b_selection": plan_b_selection,
        "route_ordering": route_ordering,
    }
