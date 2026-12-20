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
    "Bán đảo Sơn Trà",
    "Bà Nà Hills",
    "Quảng Ngãi",
]


def synthetic_geocoder(name):
    if name not in PLACES:
        return None
    i=PLACES.index(name)
    return {"name":name,"lat":1.0+i/10,"lon":2.0+i/10,
            "source":"QA_SYNTHETIC","route_ready":True}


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
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather, geocoder=synthetic_geocoder)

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
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather, geocoder=synthetic_geocoder)

    cases = [
        ["Huế", "Hội An", "Đà Nẵng"],
        ["Đà Nẵng", "Mỹ Sơn", "Hội An", "Huế"],
        ["Bà Nà Hills", "Đà Nẵng", "Bán đảo Sơn Trà", "Hội An", "Mỹ Sơn"],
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
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather, geocoder=synthetic_geocoder)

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
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather, geocoder=synthetic_geocoder)
    result = e.analyze("QA route geometry", "Ngày 1: Đà Nẵng → Hội An")

    day_route = result["days"][0]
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
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather, geocoder=synthetic_geocoder)
    result = e.analyze("QA missing route geometry", "Ngày 1: Đà Nẵng → Hội An")

    day_route = result["days"][0]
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



def test_interday_route_transfer_for_single_destination_days(monkeypatch):
    from journey_workspace_view import workspace_view
    calls = []
    def fake_route(coords):
        calls.append(coords)
        geometry = {"type": "LineString", "coordinates": [
            [float(n) for n in pair.split(",")] for pair in coords.split(";")
        ]}
        return {"ok": True, "freshness": {"state": "LIVE"}, "data": {
            "routes": [{"distance": 42000, "duration": 3600, "geometry": geometry}]}}
    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather, geocoder=synthetic_geocoder)
    result = e.analyze("QA liên ngày", "Đà Nẵng – Hội An – Huế 3 ngày 2 đêm")
    days = result["days"]
    assert [d["places"] for d in days] == [["Đà Nẵng"], ["Hội An"], ["Huế"]]
    assert [d["distance_km"] for d in days] == [0, 42, 42]
    assert [d["estimated_drive_minutes"] for d in days] == [0, 60, 60]
    assert len(calls) == 2
    assert calls[0].split(";")[-1] == calls[1].split(";")[0]
    assert [d["interday_transfer_from"] for d in days] == [None, "Đà Nẵng", "Hội An"]
    projected = workspace_view(result)
    assert projected["days"][2]["interday_transfer_from"] == "Hội An"
    assert projected["days"][2]["route_geometry"]["type"] == "LineString"


def test_interday_route_does_not_duplicate_shared_boundary_or_bridge_missing_day(monkeypatch):
    calls = []
    def fake_route(coords):
        calls.append(coords)
        return {"ok": True, "data": {"routes": [{"distance": 42000, "duration": 3600}]}}
    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather, geocoder=synthetic_geocoder)
    days = e.analyze("QA ranh giới", "Ngày 1: Đà Nẵng → Hội An\nNgày 2: Hội An → Huế")["days"]
    assert len(calls) == 2
    assert all(len(c.split(";")) == 2 for c in calls)
    assert days[1]["interday_transfer_from"] is None
    calls.clear()
    days = e.analyze("QA ngày trống", "Ngày 1: Đà Nẵng\nNgày 3: Huế")["days"]
    assert not calls
    assert days[1]["interday_transfer_from"] is None


def test_interday_route_explicit_flight_not_invented(monkeypatch):
    def unexpected_route(_coords):
        raise AssertionError("Must not infer a road transfer for explicit flight")
    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", unexpected_route)
    e = JourneyIntelligenceEngine(weather_provider=deterministic_weather, geocoder=synthetic_geocoder)
    # Fix parsed points to isolate transport/route logic from place detection.
    monkeypatch.setattr(e, "parse_days", lambda _raw: [
        {"day": 1, "text": "Đà Nẵng", "places": [e.detect_places("Đà Nẵng")[0]]},
        {"day": 2, "text": "Huế, chuyến bay", "places": [e.detect_places("Huế")[0]]},
    ])
    result = e.analyze("QA chuyển tiếp", "Đà Nẵng, Huế")
    assert result["days"][1]["distance_km"] is None
    assert result["days"][1]["interday_transfer_from"] is None
    assert result["days"][1]["interday_transfer_unknown"] is True
