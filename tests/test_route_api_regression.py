import math


def _fake_engine():
    class FakeEngine:
        def detect_places(self, name):
            data = {
                "Ha Noi": [{"name": "Ha Noi", "lat": 21.0285, "lon": 105.8542}],
                "Ninh Binh": [{"name": "Ninh Binh", "lat": 20.2506, "lon": 105.9745}],
                "Ha Long": [{"name": "Ha Long", "lat": 20.9101, "lon": 107.1839}],
            }
            return data.get(name, [])
    return FakeEngine()


def test_route_api_uses_osrm_road_distance_when_available(monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "engine", _fake_engine())
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "route", lambda coords: {
        "ok": True,
        "provider": "osrm",
        "data": {"routes": [{"distance": 200000.0, "duration": 7200.0}]},
        "freshness": {"state": "LIVE"},
    })

    client = app_module.app.test_client()
    response = client.get("/api/v1/route?places=Ha%20Noi,Ninh%20Binh,Ha%20Long")

    assert response.status_code == 200
    payload = response.get_json()
    assert len(payload["points"]) == 3
    assert payload["total_km"] == 200.0
    assert payload["estimated_drive_minutes"] == 120
    assert payload["estimated_straight_line_km"] > 0
    assert payload["route_source"] == "osrm"
    assert payload["routing_confidence"] == "LIVE"
    assert payload["route_status"] == "OK"


def test_route_api_never_labels_straight_line_as_road_distance(monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "engine", _fake_engine())
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "route", lambda coords: {
        "ok": False, "provider": "osrm", "error": "simulated provider outage",
    })

    client = app_module.app.test_client()
    response = client.get("/api/v1/route?places=Ha%20Noi,Ninh%20Binh,Ha%20Long")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total_km"] is None
    assert payload["estimated_straight_line_km"] > 0
    assert math.isfinite(payload["estimated_straight_line_km"])
    assert payload["route_source"] == "haversine-estimate"
    assert payload["routing_confidence"] == "ESTIMATE"
    assert payload["route_status"] == "PROVIDER_UNAVAILABLE"


def test_route_api_empty_input_is_safe():
    import app as app_module

    client = app_module.app.test_client()
    response = client.get("/api/v1/route")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["points"] == []
    assert payload["total_km"] == 0
    assert payload["routing_confidence"] == "NOT_APPLICABLE"


def test_route_api_requires_coordinates_for_every_stop(monkeypatch):
    import app as app_module

    class IncompleteEngine:
        def detect_places(self, name):
            if name == "Ha Noi":
                return [{"name": "Ha Noi", "lat": 21.0285, "lon": 105.8542}]
            if name == "Ninh Binh":
                return [{"name": "Ninh Binh", "lat": None, "lon": None}]
            return []

    def unexpected_route(coords):
        raise AssertionError("OSRM must not be called with incomplete coordinates")

    monkeypatch.setattr(app_module, "engine", IncompleteEngine())
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "route", unexpected_route)

    client = app_module.app.test_client()
    response = client.get("/api/v1/route?places=Ha%20Noi,Ninh%20Binh")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total_km"] is None
    assert payload["routing_confidence"] == "UNRESOLVED"
    assert payload["route_status"] == "MISSING_COORDINATES"


def test_route_api_does_not_treat_one_unresolved_place_as_zero_distance(monkeypatch):
    import app as app_module

    class UnknownEngine:
        def detect_places(self, name):
            return []

    monkeypatch.setattr(app_module, "engine", UnknownEngine())
    client = app_module.app.test_client()
    response = client.get("/api/v1/route?places=Unknown%20Place")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total_km"] is None
    assert payload["routing_confidence"] == "UNRESOLVED"
    assert payload["route_status"] == "MISSING_COORDINATES"


def test_route_api_rejects_out_of_range_single_stop_coordinates(monkeypatch):
    import app as app_module

    class InvalidCoordinateEngine:
        def detect_places(self, name):
            return [{"name": name, "lat": 200, "lon": 108}]

    monkeypatch.setattr(app_module, "engine", InvalidCoordinateEngine())
    client = app_module.app.test_client()
    response = client.get("/api/v1/route?places=Invalid%20Point")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["total_km"] is None
    assert payload["routing_confidence"] == "UNRESOLVED"
    assert payload["route_status"] == "MISSING_COORDINATES"


def test_route_api_passes_osrm_coordinates_in_lon_lat_order(monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "engine", _fake_engine())
    seen = {}

    def fake_route(coords):
        seen["coords"] = coords
        return {
            "ok": True,
            "provider": "osrm",
            "data": {"routes": [{"distance": 1000.0, "duration": 60.0}]},
        }

    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "route", fake_route)
    client = app_module.app.test_client()
    response = client.get("/api/v1/route?places=Ha%20Noi,Ninh%20Binh")

    assert response.status_code == 200
    assert seen["coords"] == "105.8542,21.0285;105.9745,20.2506"
