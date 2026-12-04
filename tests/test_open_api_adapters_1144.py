from api_adapters import OpenAPIAdapter, API_LAYER_VERSION

def test_adapter_status_contract():
    s=OpenAPIAdapter().status()
    assert s["version"] == API_LAYER_VERSION
    assert {"weather","geocoding","routing"} <= set(s["providers"])

def test_weather_adapter_normalizes_public_response(monkeypatch):
    a=OpenAPIAdapter()
    monkeypatch.setattr("api_adapters.open_meteo_weather", lambda *args: {"ok":True,"provider":"open_meteo","data":{"daily":{"time":["2026-11-25"],"weather_code":[61],"temperature_2m_min":[20],"temperature_2m_max":[27],"precipitation_probability_max":[80],"wind_speed_10m_max":[25]}}})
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
        "data": {"daily": {}}
    })
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [], geocoder=lambda n: None)
    r=e.analyze("Tour", "Ngày 1: Đà Nẵng → Hội An")
    assert r["external_data_state"] == "LIVE"
    assert set(r["weather_provider_status"]) == {"Đà Nẵng", "Hội An"}
    assert all(v == "LIVE" for v in r["weather_provider_status"].values())
    assert r["route_provider_status"][1]["state"] == "LIVE"

def test_journey_external_error_state_is_visible_without_breaking_result(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.route", lambda coords: {
        "ok": False, "provider": "osrm", "error": "route outage",
        "freshness": {"state": "ERROR"}
    })
    monkeypatch.setattr("journey_engine.engine.OPEN_API_ADAPTER.geocode", lambda name: {"ok":False})
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [], geocoder=lambda n: None)
    r=e.analyze("Tour", "Ngày 1: Đà Nẵng → Hội An")
    assert r["external_data_state"] == "MIXED_DEGRADED"
    assert r["route_provider_status"][1]["state"] == "ERROR"
    assert r["days"][0]["distance_km"] > 0
    assert r["days"][0]["routing_confidence"] == "ESTIMATE"
    assert r["days"][0]["estimated_drive_minutes"] is not None
    assert "plan_b" in r and r["plan_b"]


def test_journey_geocode_failure_preserves_place_without_fake_coordinates(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.resolve_known_place", lambda text: [{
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
    assert r["days"][0]["distance_km"] == 0
    assert r["route_provider_status"] == {}
    assert r["external_data_state"] == "MIXED_DEGRADED"


def test_journey_partial_geocode_failure_keeps_resolved_route_separate(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine
    monkeypatch.setattr("journey_engine.engine.resolve_known_place", lambda text: [])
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
    assert r["days"][0]["routing_confidence"] == "ESTIMATE" or r["route_provider_status"] == {}


def test_osm_adapter_normalizes_nominatim_top_level_list(monkeypatch):
    a=OpenAPIAdapter()
    monkeypatch.setattr("api_adapters.osm_search_place", lambda *args: {
        "ok": True, "provider": "osm_nominatim", "data": [
            {"name": "Chùa Cầu", "lat": "15.8777", "lon": "108.3268"},
            None,
            "invalid-row",
        ]
    })
    out=a.osm_search("Chùa Cầu", 5)
    assert out["ok"] is True
    assert out["data"]["results"] == [
        {"name": "Chùa Cầu", "lat": "15.8777", "lon": "108.3268"}
    ]


def test_osm_adapter_preserves_existing_object_payload(monkeypatch):
    a=OpenAPIAdapter()
    expected=[{"name": "Đà Nẵng", "display_name": "Đà Nẵng, Việt Nam"}]
    monkeypatch.setattr("api_adapters.osm_search_place", lambda *args: {
        "ok": True, "provider": "osm_nominatim", "data": {"results": expected}
    })
    out=a.osm_search("Đà Nẵng", 5)
    assert out["data"]["results"] == expected


def test_nominatim_provider_rate_limit_is_enforced(monkeypatch):
    import public_apis

    public_apis._RATE_LIMIT_LAST_REQUEST.clear()
    clock = [100.0]
    sleeps = []
    monkeypatch.setattr(public_apis.time, "monotonic", lambda: clock[0])

    def fake_sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(public_apis.time, "sleep", fake_sleep)
    public_apis._respect_provider_rate_limit("osm_nominatim")
    public_apis._respect_provider_rate_limit("osm_nominatim")
    assert sleeps and sleeps[0] >= 1.0


def test_osm_adapter_uses_stale_success_when_refresh_is_rate_limited(monkeypatch):
    import api_adapters

    adapter = OpenAPIAdapter()
    adapter.cache_ttls["osm"] = 1
    clock = [100.0]
    monkeypatch.setattr(api_adapters.time, "time", lambda: clock[0])
    responses = [
        {"ok": True, "provider": "osm_nominatim", "data": [
            {"name": "Chùa Cầu", "display_name": "Chùa Cầu, Hội An"}
        ]},
        {"ok": False, "provider": "osm_nominatim", "error": "HTTP Error 629"},
    ]

    def fake_search(*_args):
        return responses.pop(0)

    monkeypatch.setattr("api_adapters.osm_search_place", fake_search)
    first = adapter.osm_search("Chùa Cầu", 5)
    clock[0] = 102.0
    second = adapter.osm_search("Chùa Cầu", 5)
    assert first["ok"] is True
    assert second["ok"] is True
    assert second["cache"] == "stale"
    assert second["freshness"]["state"] == "STALE"
    assert second["stale_error"] == "HTTP Error 629"
