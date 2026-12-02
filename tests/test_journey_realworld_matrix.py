from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from journey_engine import JourneyIntelligenceEngine
import journey_engine.engine as engine_module


PLACES = ["Đà Nẵng", "Hội An", "Huế", "Mỹ Sơn", "Sơn Trà", "Bà Nà Hills", "Quảng Ngãi"]


def deterministic_weather(_place):
    return [
        {
            "date": f"2026-12-{2+i:02d}",
            "condition": "Trời quang" if i != 1 else "Mưa",
            "code": 0 if i != 1 else 61,
            "tmin": 20,
            "tmax": 28,
            "rain": 10 if i != 1 else 60,
            "wind": 15,
        }
        for i in range(7)
    ]


def test_100_itineraries_1_to_7_days_keep_day_and_place_coverage(monkeypatch):
    def fake_route(_coords):
        return {
            "ok": True,
            "provider": "qa-osrm",
            "freshness": {"state": "LIVE"},
            "data": {"routes": [{"distance": 42000, "duration": 3600}]},
        }

    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)

    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather)

    checked = 0
    for case in range(100):
        days = (case % 7) + 1
        offset = case % len(PLACES)
        route = [PLACES[(offset + i) % len(PLACES)] for i in range(days)]
        raw = "\n".join(f"Ngày {i+1}: {route[i]}" for i in range(days))

        result = e.analyze(f"QA tuyến {case+1}", raw)

        assert [d["day"] for d in result["days"]] == list(range(1, days + 1))
        assert all(d["places"] for d in result["days"])
        assert len(result["weather_impact"]) == days
        assert len(result["plan_b"]) == days
        assert all(len(result["weather"][name]) == 7 for name in result["weather"])
        assert result["quality"]["score"] >= 0
        checked += 1

    assert checked == 100


def test_route_order_is_preserved_for_reverse_and_mixed_sequences():
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather)

    cases = [
        ["Huế", "Hội An", "Đà Nẵng"],
        ["Đà Nẵng", "Mỹ Sơn", "Hội An", "Huế"],
        ["Bà Nà Hills", "Đà Nẵng", "Sơn Trà", "Hội An", "Mỹ Sơn"],
    ]

    for route in cases:
        raw = "\n".join(f"Ngày {i+1}: {name}" for i, name in enumerate(route))
        result = e.analyze("QA reverse/mixed", raw)
        assert [[p["name"] for p in d["places"]] for d in result["days"]] == [[name] for name in route]


def test_maximum_supported_itinerary_is_14_days():
    e = JourneyIntelligenceEngine(weather_provider=lambda _p: [])
    raw = "\n".join(f"Ngày {i}: Đà Nẵng" for i in range(1, 16))
    days = e.parse_days(raw)
    assert len(days) == 14
    assert [d["day"] for d in days] == list(range(1, 15))
