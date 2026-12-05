from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from journey_engine import JourneyIntelligenceEngine
import journey_engine.engine as engine_module


PLACES = [
    "Đà Nẵng",
    "Hội An",
    "Huế",
    "Mỹ Sơn",
    "Sơn Trà",
    "Bà Nà Hills",
    "Quảng Ngãi",
]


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


def test_100_itineraries_1_to_7_days_keep_day_place_and_enrichment_coverage(monkeypatch):
    def fake_route(coords):
        point_count = len(str(coords).split(";"))
        return {
            "ok": True,
            "provider": "qa-osrm",
            "freshness": {"state": "LIVE"},
            "data": {
                "routes": [{
                    "distance": max(1, point_count - 1) * 42000,
                    "duration": max(1, point_count - 1) * 3600,
                }]
            },
        }

    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather)

    for case in range(100):
        days = (case % 7) + 1
        offset = case % len(PLACES)

        lines = []
        for i in range(days):
            a = PLACES[(offset + i) % len(PLACES)]
            b = PLACES[(offset + i + 1) % len(PLACES)]
            lines.append(f"Ngày {i+1}: {a} → {b}")

        result = e.analyze(f"QA tuyến {case+1}", "\n".join(lines))

        assert [d["day"] for d in result["days"]] == list(range(1, days + 1))
        assert len(result["days"]) == days

        # Guard the old production failure: a multi-day itinerary must not
        # collapse to Day 1 or silently drop a route segment.
        for day in result["days"]:
            assert len(day["places"]) >= 2
            assert day["distance_km"] is not None
            assert day["estimated_drive_minutes"] is not None

        assert len(result["weather_impact"]) == days
        assert len(result["plan_b"]) == days
        assert all(
            len(result["weather"][name]) == 7
            for name in result["weather"]
        )
        assert result["quality"]["score"] >= 0


def test_route_order_is_preserved_for_reverse_and_mixed_sequences(monkeypatch):
    def fake_route(_coords):
        return {
            "ok": True,
            "provider": "qa-osrm",
            "freshness": {"state": "LIVE"},
            "data": {"routes": [{"distance": 84000, "duration": 7200}]},
        }

    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather)

    cases = [
        ["Huế", "Hội An", "Đà Nẵng"],
        ["Đà Nẵng", "Mỹ Sơn", "Hội An", "Huế"],
        ["Bà Nà Hills", "Đà Nẵng", "Sơn Trà", "Hội An", "Mỹ Sơn"],
    ]

    for route in cases:
        raw = f"Ngày 1: {' → '.join(route)}"
        result = e.analyze("QA reverse/mixed", raw)
        assert result["days"][0]["places"] == route
        assert result["days"][0]["distance_km"] is not None


def test_mixed_known_and_new_segment_is_not_dropped(monkeypatch):
    def fake_route(_coords):
        return {
            "ok": True,
            "provider": "qa-osrm",
            "freshness": {"state": "LIVE"},
            "data": {"routes": [{"distance": 84000, "duration": 7200}]},
        }

    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather)

    original_geocoder = e.geocoder

    def fake_geocoder(name):
        if name == "Điểm Mới":
            return {
                "name": "Điểm Mới",
                "lat": 16.2,
                "lon": 108.1,
                "source": "qa-geocoder",
                "route_ready": True,
            }
        return original_geocoder(name)

    e.geocoder = fake_geocoder
    result = e.analyze("QA mixed coverage", "Ngày 1: Điểm Mới → Đà Nẵng → Hội An")

    names = result["days"][0]["places"]
    assert "Điểm Mới" in names
    assert "Đà Nẵng" in names
    assert "Hội An" in names
    assert result["days"][0]["distance_km"] is not None



def test_live_osrm_geometry_is_preserved_for_downstream_corridor_analysis(monkeypatch):
    geometry = {
        "type": "LineString",
        "coordinates": [[108.2022, 16.0544], [108.25, 16.1], [108.338, 15.8801]],
    }

    def fake_route(_coords):
        return {
            "ok": True,
            "provider": "qa-osrm",
            "freshness": {"state": "LIVE"},
            "data": {"routes": [{"distance": 42000, "duration": 3600, "geometry": geometry}]},
        }

    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather)
    result = e.analyze("QA route geometry", "Ngày 1: Đà Nẵng → Hội An")

    day_route = result["route"][0]
    assert day_route["route_geometry"] == geometry
    assert day_route["route_geometry_status"] == "LIVE_OSRM_GEOJSON"


def test_route_geometry_is_not_fabricated_when_provider_omits_it(monkeypatch):
    def fake_route(_coords):
        return {
            "ok": True,
            "provider": "qa-osrm",
            "freshness": {"state": "LIVE"},
            "data": {"routes": [{"distance": 42000, "duration": 3600}]},
        }

    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather)
    result = e.analyze("QA missing route geometry", "Ngày 1: Đà Nẵng → Hội An")

    day_route = result["route"][0]
    assert day_route["route_geometry"] is None
    assert day_route["route_geometry_status"] == "GEOMETRY_UNAVAILABLE"


def test_weather_fallback_still_guarantees_seven_slots():
    e = JourneyIntelligenceEngine(weather_provider=lambda _p: [])
    result = e.analyze("QA weather fallback", "Ngày 1: Đà Nẵng → Hội An")

    for name in result["weather"]:
        assert len(result["weather"][name]) == 7


def test_maximum_supported_itinerary_is_14_days():
    e = JourneyIntelligenceEngine(weather_provider=lambda _p: [])
    raw = "\n".join(f"Ngày {i}: Đà Nẵng" for i in range(1, 16))
    days = e.parse_days(raw)
    assert len(days) == 14
    assert [d["day"] for d in days] == list(range(1, 15))
