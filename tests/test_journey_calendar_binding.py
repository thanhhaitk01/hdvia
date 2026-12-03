from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from journey_engine import JourneyIntelligenceEngine


def test_compact_multi_place_journey_preserves_all_days_and_calendar_weather():
    def weather(_place):
        return [
            {"date": f"2026-12-{3+i:02d}", "condition": f"Ngày {i+1}", "code": 0,
             "tmin": 20, "tmax": 28, "rain": 5, "wind": 12}
            for i in range(7)
        ]

    engine = JourneyIntelligenceEngine(weather_provider=weather)
    result = engine.analyze(
        "Đà Nẵng – Hội An – Huế 3 ngày",
        "Đà Nẵng – Hội An – Huế 3 ngày",
        start_date="2026-12-03",
    )

    assert [d["day"] for d in result["days"]] == [1, 2, 3]
    assert [[p["name"] for p in d["places"]] for d in result["days"]] == [
        ["Đà Nẵng"], ["Hội An"], ["Huế"]
    ]
    assert [d["date"] for d in result["days"]] == [
        "2026-12-03", "2026-12-04", "2026-12-05"
    ]

    weather_by_day = result["weather_by_day"]
    assert weather_by_day["1"]["Đà Nẵng"][0]["date"] == "2026-12-03"
    assert weather_by_day["2"]["Hội An"][0]["date"] == "2026-12-04"
    assert weather_by_day["3"]["Huế"][0]["date"] == "2026-12-05"


def test_weather_binding_does_not_fall_back_to_forecast_slot_for_future_start_date():
    def weather(_place):
        return [
            {"date": f"2026-12-{3+i:02d}", "condition": f"Ngày {i+1}", "code": 0,
             "tmin": 20, "tmax": 28, "rain": 5, "wind": 12}
            for i in range(7)
        ]

    engine = JourneyIntelligenceEngine(weather_provider=weather)
    result = engine.analyze(
        "Tour 3 ngày",
        "Ngày 1: Đà Nẵng\nNgày 2: Hội An\nNgày 3: Huế",
        start_date="2026-12-05",
    )

    assert result["weather_by_day"]["1"]["Đà Nẵng"][0]["date"] == "2026-12-05"
    assert result["weather_by_day"]["2"]["Hội An"][0]["date"] == "2026-12-06"
    assert result["weather_by_day"]["3"]["Huế"][0]["date"] == "2026-12-07"

def test_compact_brief_does_not_collapse_all_destinations_into_first_day():
    engine = JourneyIntelligenceEngine(weather_provider=lambda _p: [])
    result = engine.analyze(
        "Đà Nẵng – Hội An – Huế 3 ngày",
        "Đà Nẵng – Hội An – Huế 3 ngày",
    )
    assert [d["places"][0]["name"] for d in result["days"]] == ["Đà Nẵng", "Hội An", "Huế"]