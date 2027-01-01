"""Isolated Tour/Tuyến regression probe on transcriptions and synthetic delays.

This runner tests the schedule and handoff functions used by web requests.
No OCR, live routes, forecasts, credentials, publications or campaign votes.
"""
import json
import os
from pathlib import Path

from journey_operations import guide_decision_answer, resolve_departure, review_schedule
from tour_connections import day_connections, delay_advice
from tests.test_user_tour_posters import HUE, LYSON, parsed


ROAD = """Ngày 1: Huế
08:00–09:00: Xe từ Huế đến Đà Nẵng
09:20–10:00: Tham quan bảo tàng
Ngày 2: Hội An
09:00: Tham quan Phố cổ"""


def review(text):
    return {"operations": review_schedule(text, parsed(text), resolve_departure(text))}


def evaluate():
    hue = review(HUE)
    island = review(LYSON)
    road = review(ROAD)
    overlap = review(ROAD.replace("09:20", "08:50"))
    option = review(ROAD.replace("Tham quan bảo tàng", "Tham quan bảo tàng hoặc nghỉ ngơi"))
    h = hue["operations"]["days"]
    i = island["operations"]["days"]
    brief = guide_decision_answer(island)
    off_day = guide_decision_answer({**island, "weather_impact": [
        {"day": 1, "forecast_dates": ["2026-12-09"], "action": "REJECT_WRONG_DAY"}]})
    arrival = delay_advice("Ngày 1 xe đến trễ 30 phút", road) or {}
    departure = delay_advice("Ngày 1 xe khởi hành trễ 30 phút", road) or {}
    ambiguous = delay_advice("Xe đến trễ 30 phút", road) or {}
    checks = {
        "hue_preserve_six_days": [d["day"] for d in h] == list(range(1, 7)),
        "hue_no_guessed_year": not hue["operations"]["start_date"] and
                               any(x["code"] == "DEPARTURE_REQUIRED" for x in hue["operations"]["issues"]),
        "hue_back_to_back": len(h) >= 2 and any(
            x["start"] == "15:40" and x["gap_minutes"] == 0 for x in day_connections(hue, h[1])),
        "hoi_an_handoff": len(h) >= 4 and any(
            x["start"] == "16:45" and x["gap_minutes"] == 30 for x in day_connections(hue, h[3])),
        "island_date_rollover": [d["date"] for d in i] ==
                                 ["2027-02-26", "2027-02-27", "2027-02-28", "2027-03-01"],
        "island_air_and_sea": bool(i) and {"AIR", "SEA"} <= set(i[0]["modes"]),
        "island_marine_confirmation": any(x["code"] == "MARINE_CONFIRM" and x["day"] == 1
                                           for x in island["operations"]["issues"]),
        "island_choice": "Bà Nà hoặc Tắm Khoáng Thần Tài" in brief and "chốt một phương án" in brief,
        "island_wrong_forecast": "REJECT_WRONG_DAY" not in off_day and "Dự phòng" in off_day,
        "no_invented_route": all(leg.get("distance_km") is None and leg.get("duration_minutes") is None
                                 for d in i + h for leg in d["transfer_segments"]),
        "arrival_shortfall": arrival.get("late_minutes") == 10 and "09:30" in arrival.get("answer", ""),
        "departure_not_arrival": bool(departure.get("answer")) and "late_minutes" not in departure,
        "ambiguous_day": bool(ambiguous.get("answer")) and "late_minutes" not in ambiguous,
        "overlap_not_slack": not day_connections(overlap, overlap["operations"]["days"][0]),
        "option_not_required": not day_connections(option, option["operations"]["days"][0]),
    }
    return {"scope": "ISOLATED_TOUR_OPERATIONS", "sha": os.getenv("GITHUB_SHA"),
            "transcribed_itineraries": 2, "checks": len(checks), "passed": sum(checks.values()),
            "failed": sorted(k for k, passed in checks.items() if not passed),
            "training_credit": False, "release_authorized": False, "external_calls": 0}


if __name__ == "__main__":
    report = evaluate()
    content = json.dumps(report, sort_keys=True, separators=(",", ":"))
    output = Path("qa-results/tour-operations.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content)
    print("HDVIA_TOUR_OPERATIONS", content)
    if report["failed"]:
        raise SystemExit(1)
