import math


def test_route_api_uses_exported_haversine_and_returns_distance(monkeypatch):
    import app as app_module

    class FakeEngine:
        def detect_places(self, name):
            data = {
                "Ha Noi": [{"name": "Ha Noi", "lat": 21.0285, "lon": 105.8542}],
                "Ninh Binh": [{"name": "Ninh Binh", "lat": 20.2506, "lon": 105.9745}],
                "Ha Long": [{"name": "Ha Long", "lat": 20.9101, "lon": 107.1839}],
            }
            return data.get(name, [])

    monkeypatch.setattr(app_module, "engine", FakeEngine())
    client = app_module.app.test_client()
    response = client.get("/api/v1/route?places=Ha%20Noi,Ninh%20Binh,Ha%20Long")

    assert response.status_code == 200
    payload = response.get_json()
    assert len(payload["points"]) == 3
    assert payload["total_km"] > 0
    assert math.isfinite(payload["total_km"])


def test_route_api_empty_input_is_safe():
    import app as app_module

    client = app_module.app.test_client()
    response = client.get("/api/v1/route")

    assert response.status_code == 200
    assert response.get_json() == {"points": [], "total_km": 0}
