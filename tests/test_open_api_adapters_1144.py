from datetime import datetime

from api_adapters import OpenAPIAdapter, API_LAYER_VERSION
from tests.test_weather_shared import sample
from weather_tour_analysis import LOCAL

def test_adapter_status_contract():
    s=OpenAPIAdapter().status()
    assert s["version"] == API_LAYER_VERSION
    assert {"weather","geocoding","routing"} <= set(s["providers"])


def test_unapproved_production_services_stop_before_provider_and_cache(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("HDVIA_SHARED_WEATHER_CACHE", "1")
    adapter = OpenAPIAdapter()
    adapter.live_weather = adapter.live_geocoding = adapter.live_osm = True
    adapter.live_air_quality = adapter.live_marine = True

    def no_access(*args, **kwargs):
        raise AssertionError("A provider hold must precede cache or network access")

    monkeypatch.setattr("weather_shared.fetch_shared", no_access)
    monkeypatch.setattr(adapter, "_cached", no_access)
    for method, args in ((adapter.weather, (16.05, 108.2)),
                         (adapter.geocode, ("Đà Nẵng",)), (adapter.geocode_exact, ("Đà Nẵng",)),
                         (adapter.air_quality, (16.05, 108.2)), (adapter.marine, (16.05, 108.2))):
        result = method(*args)
        assert result["failure_class"] == "HOSTED_PROVIDER_LICENSE_REQUIRED"
        assert result["disabled"] is True and result["attempts"] == 0
    for result in (adapter.reverse_admin(16.05, 108.2), adapter.osm_search("Đà Nẵng")):
        assert result["failure_class"] == "SHARED_PROVIDER_LIMIT_REQUIRED"
        assert result["disabled"] is True and result["attempts"] == 0

    status = adapter.status()["providers"]
    for provider in ("weather", "geocoding", "air_quality", "marine"):
        assert status[provider]["enabled"] is False
        assert status[provider]["hold"] == "HOSTED_PROVIDER_LICENSE_REQUIRED"
    assert status["osm"]["nominatim_enabled"] is False
    assert status["osm"]["nominatim_hold"] == "SHARED_PROVIDER_LIMIT_REQUIRED"

def test_weather_adapter_normalizes_public_response(monkeypatch):
    a=OpenAPIAdapter()
    monkeypatch.setattr("api_adapters.open_meteo_weather",
                        lambda *args: sample(start=datetime.now(LOCAL).date()))
    out=a.weather(16.05,108.2,7)
    assert out["ok"] is True and out["provider"] == "open_meteo"

def test_routing_is_safe_off_by_default():
    a=OpenAPIAdapter()
    a.live_routing=False
    out=a.route("108.2,16.05;108.3,15.88")
    assert out["ok"] is False and out["disabled"] is True

def test_journey_engine_uses_live_route_when_enabled(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.route", lambda coords: {
        "ok": True, "data": {"routes": [{"distance": 123400.0, "duration": 11100.0}]}, "provider": "osrm"
    })
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {"ok":False})
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.weather", lambda *args: {"ok":False})
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.live_routing", True)
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [], geocoder=lambda n: None)
    r=e.analyze("Tour", "Ngày 1: Đà Nẵng → Hội An")
    assert r["days"][0]["routing_source"] == "osrm-live"
    assert r["days"][0]["estimated_drive_minutes"] == 185

def test_journey_route_provider_error_keeps_distance_contract(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.route", lambda coords: {
        "ok": False, "provider": "osrm", "error": "simulated route outage",
        "freshness": {"state": "ERROR"}
    })
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {"ok":False})
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.weather", lambda *args: {"ok":False})
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.live_routing", True)
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [], geocoder=lambda n: None)
    r=e.analyze("Tour", "Ngày 1: Đà Nẵng → Hội An")
    day=r["days"][0]
    assert day["routing_source"] == "hdvia-haversine-estimate"
    assert day["routing_confidence"] == "ESTIMATE"
    assert isinstance(day["distance_km"], (int,float)) and day["distance_km"] > 0
    assert day["estimated_drive_minutes"] is not None
    assert r["feasibility"]["estimated_routing_days"] == 1

def test_journey_weather_provider_error_keeps_seven_day_contract(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {"ok":False})
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.weather", lambda *args: {
        "ok": False, "provider": "open_meteo", "error": "simulated weather outage",
        "freshness": {"state": "ERROR"}
    })
    e=JourneyIntelligenceEngine(weather_provider=None, geocoder=lambda n: None)
    r=e.analyze("Tour", "Ngày 1: Đà Nẵng → Hội An")
    assert set(r["weather"]) == {"Đà Nẵng", "Hội An"}
    assert all(len(r["weather"][name]) == 7 for name in r["weather"])
    assert all(item["code"] == -1 for name in r["weather"] for item in r["weather"][name])
    assert all(risk["level"] == "UNKNOWN" for risk in r["risk_map"].values())
    assert all(item["level"] == "UNKNOWN" for item in r["weather_impact"])
    assert all("action" in item for item in r["plan_b"])

def _valid_vietnam_daily():
    from datetime import datetime,timezone,timedelta
    today=datetime.now(timezone(timedelta(hours=7))).date()
    return {"time":[str(today+timedelta(days=i)) for i in range(7)],
            "weather_code":[1]*7,"temperature_2m_min":[22]*7,"temperature_2m_max":[28]*7,
            "precipitation_probability_max":[20]*7,"wind_speed_10m_max":[12]*7}


def test_journey_exposes_external_provider_states(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.route", lambda coords: {
        "ok": True, "provider": "osrm",
        "data": {"routes": [{"distance": 123400.0, "duration": 11100.0}]},
        "freshness": {"state": "LIVE"}
    })
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {"ok":False})
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.weather", lambda *args: {
        "ok": True, "provider": "open_meteo", "freshness": {"state": "LIVE"},
        "data": {"daily": _valid_vietnam_daily()}
    })
    e=JourneyIntelligenceEngine(weather_provider=None, geocoder=lambda n: None)
    r=e.analyze("Tour", "Ngày 1: Đà Nẵng → Hội An")
    assert r["external_data_state"] == "LIVE"
    assert set(r["weather_provider_status"]) == {"Đà Nẵng", "Hội An"}
    assert all(v == "LIVE" for v in r["weather_provider_status"].values())
    assert r["route_provider_status"][1]["state"] == "LIVE"

def test_empty_forecast_does_not_become_live_when_route_succeeds(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.route", lambda coords: {
        "ok":True,"provider":"osrm","data":{"routes":[{"distance":30000.0,"duration":2400.0}]},
        "freshness":{"state":"LIVE"}})
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {"ok":False})
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.weather", lambda *args: {
        "ok":True,"provider":"open_meteo","freshness":{"state":"LIVE"},"data":{"daily":{}}})
    r=JourneyIntelligenceEngine(weather_provider=None,geocoder=lambda n:None).analyze("Tour","Ngày 1: Đà Nẵng → Hội An")
    assert r["external_data_state"]=="MIXED_DEGRADED"
    assert r["route_provider_status"][1]["state"]=="LIVE"
    assert all(v=="ERROR" for v in r["weather_provider_status"].values())
    assert all(x["level"]=="UNKNOWN" for x in r["risk_map"].values())


def test_journey_external_error_state_is_visible_without_breaking_result(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.route", lambda coords: {
        "ok": False, "provider": "osrm", "error": "route outage",
        "freshness": {"state": "ERROR"}
    })
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {"ok":False})
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [], geocoder=lambda n: None)
    r=e.analyze("Tour", "Ngày 1: Đà Nẵng → Hội An")
    # An injected empty forecast and a failed route are both errors.
    assert r["external_data_state"] == "ERROR"
    assert all(v == "ERROR" for v in r["weather_provider_status"].values())
    assert r["route_provider_status"][1]["state"] == "ERROR"
    assert r["days"][0]["distance_km"] > 0
    assert r["days"][0]["routing_confidence"] == "ESTIMATE"
    assert r["days"][0]["estimated_drive_minutes"] is not None
    assert "plan_b" in r and r["plan_b"]


def test_journey_geocode_failure_preserves_place_without_fake_coordinates(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.resolve_known_place", lambda text, *, limit=8: [{
        "name": "Điểm Mới Chưa Có Tọa Độ",
        "province": "Đà Nẵng",
        "region": "Miền Trung",
        "catalog": {}
    }])
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {
        "ok": False, "provider": "open_meteo_geocoding",
        "error": "simulated geocode outage",
        "freshness": {"state": "ERROR"}
    })
    monkeypatch.setattr("journey_engine.engine.JourneyIntelligenceEngine._nominatim", lambda self, name: None)
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [], geocoder=lambda n: None)
    r=e.analyze("Tour", "Ngày 1: Điểm Mới Chưa Có Tọa Độ")
    place=next(p for p in r["places"] if p["name"] == "Điểm Mới Chưa Có Tọa Độ")
    assert place["lat"] is None and place["lon"] is None
    assert place["route_ready"] is False
    assert r["geocode_provider_status"][place["name"]]["state"] == "ERROR"
    # Missing coordinates are unknown, not a measured zero-length trip.
    day = r["days"][0]
    assert day["distance_km"] is None
    assert day["estimated_drive_minutes"] is None
    assert day["routing_confidence"] == "UNKNOWN"
    assert day["routing_source"] == "unavailable"
    assert day["route_geometry"] is None
    assert r["route_provider_status"][day["day"]]["state"] == "ERROR"
    assert r["feasibility"]["unknown_routing_days"] >= 1
    assert "chưa đủ dữ liệu" in r["journey_memory"]["summary"]
    assert r["external_data_state"] == "ERROR"


def test_journey_partial_geocode_failure_keeps_resolved_route_separate(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.resolve_known_place", lambda text, *, limit=8: [])
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.route", lambda coords: {
        "ok": True, "provider": "osrm",
        "data": {"routes": [{"distance": 123400.0, "duration": 11100.0}]},
        "freshness": {"state": "LIVE"}
    })
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {"ok": False})
    e=JourneyIntelligenceEngine(
        weather_provider=lambda p: [],
        geocoder=lambda name: (
            {"name": "Điểm Có Tọa Độ", "lat": 16.05, "lon": 108.20, "source": "test-geocoder"}
            if "Điểm Có Tọa Độ" in name else None
        )
    )
    # The direct fallback resolver is exercised only when the engine cannot use its
    # catalog/cache. One unresolved point must not be converted into a fake route.
    r=e.analyze("Tour", "Ngày 1: Điểm Có Tọa Độ → Điểm Không Có Tọa Độ")
    names={p["name"] for p in r["places"]}
    assert "Điểm Có Tọa Độ" in names
    day = r["days"][0]
    if any(p.get("lat") is None or p.get("lon") is None for p in r["places"]):
        assert day["distance_km"] is None
        assert day["estimated_drive_minutes"] is None
        assert day["routing_confidence"] == "UNKNOWN"
        assert day["route_geometry"] is None
    else:
        assert day["routing_confidence"] in {"ESTIMATE", "LIVE"}


def test_cache_coalesces_concurrent_success_without_sharing_mutable_data(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    adapter = OpenAPIAdapter()
    calls = []
    def provider(*args):
        calls.append(1)
        return sample(start=datetime.now(LOCAL).date())
    monkeypatch.setattr("api_adapters.open_meteo_weather", provider)
    adapter.live_weather = True
    adapter.cache_ttls["weather"] = 300
    barrier = threading.Barrier(4)
    def request(_):
        barrier.wait(timeout=5)
        return adapter.weather(16.05,108.2,7)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(request, range(4)))
    assert len(calls) == 1
    assert sum(row["cache"] == "hit" for row in rows) == 3
    rows[0]["data"]["daily"]["weather_code"].append(9)
    assert adapter.weather(16.05,108.2,7)["data"]["daily"]["weather_code"] == [1] * 7


def test_cache_does_not_reuse_expired_or_failed_data(monkeypatch):
    import api_adapters as module
    a = OpenAPIAdapter()
    now = [100.0]
    monkeypatch.setattr(module.time, "time", lambda: now[0])
    assert a._cached("x", lambda: {"ok": True, "data": 1}, ttl=3)["ok"]
    now[0] = 104.0
    assert not a._cached("x", lambda: {"ok": False}, ttl=3)["ok"]
    assert a._cached("x", lambda: {"ok": True, "data": 2}, ttl=3)["data"] == 2


def test_reverse_admin_uses_exact_coordinate_cache(monkeypatch):
    a = OpenAPIAdapter()
    a.live_osm = True
    calls = []
    def lookup(lat, lon):
        calls.append((lat,lon))
        return {"ok": True, "data": {"address": {"village": "QA"}}}
    monkeypatch.setattr("api_adapters.reverse_admin_lookup", lookup)
    a.reverse_admin(16.001,108.0)
    assert a.reverse_admin(16.001,108.0)["cache"] == "hit"
    a.reverse_admin(16.002,108.0)
    assert len(calls) == 2
    a.live_osm = False
    assert a.reverse_admin(16.001,108.0)["disabled"]
