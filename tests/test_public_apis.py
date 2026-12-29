from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from public_apis import PROVIDERS, PublicProvider, weather, geocode, air_quality, marine, search_place, route, wikipedia_search, wikidata_search, country


def test_eight_travel_api_groups_registered():
    expected = {"open_meteo","open_meteo_geocoding","open_meteo_air_quality","open_meteo_marine","osm_nominatim","wikipedia","wikidata","rest_countries"}
    assert expected.issubset(PROVIDERS.keys())
    assert "osrm" not in PROVIDERS


def test_provider_urls_are_https_and_named():
    for p in PROVIDERS.values():
        assert p.base_url.startswith("https://")
        assert p.name


def test_request_builders_expose_normalized_functions():
    for fn in (weather, geocode, air_quality, marine, search_place, route, wikipedia_search, wikidata_search, country):
        assert callable(fn)

def test_route_requests_full_geojson_geometry_in_same_osrm_call(monkeypatch):
    captured = {}
    endpoint = "https://reviewed-router.example.invalid"
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", endpoint)
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_PROFILES", "driving")

    def fake_get(self, path, params, **transport):
        assert self.name == "osrm"
        assert self.base_url == endpoint
        captured.update({"path": path, "params": params, **transport})
        return {
            "ok": True,
            "data": {
                "routes": [{
                    "distance": 1234,
                    "duration": 567,
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[107.0, 16.0], [107.1, 16.1]],
                    },
                }]
            },
        }

    # PublicProvider is immutable; patch the method on its class for this
    # test only. The fixture asserts the exact expected provider above.
    monkeypatch.setattr(PublicProvider, "get", fake_get)
    result = route("107.0,16.0;107.1,16.1")

    assert captured["path"] == "/route/v1/driving/107.0,16.0;107.1,16.1"
    assert captured["params"]["overview"] == "full"
    assert captured["params"]["geometries"] == "geojson"
    assert captured["params"]["steps"] == "false"
    assert captured["follow_redirects"] is False
    assert captured["max_attempts"] == 1
    assert result["data"]["routes"][0]["geometry"]["type"] == "LineString"
    assert len(result["data"]["routes"][0]["geometry"]["coordinates"]) == 2


def test_router_requires_reviewed_endpoint_and_profile(monkeypatch):
    def no_transport(*_args, **_kwargs):
        raise AssertionError("Unapproved router would issue an HTTP request")

    monkeypatch.setattr(PublicProvider, "get", no_transport)
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_PROFILES", "driving")
    for base in ("", "http://reviewed-router.example.invalid", "https://router.project-osrm.org",
                 "https://routing.openstreetmap.de/routed-car", "https://reviewed-router.example.invalid?key=fixture"):
        monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", base)
        assert route("1,2;3,4")["failure_class"] == "REVIEWED_ENDPOINT_REQUIRED"
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", "https://reviewed-router.example.invalid")
    assert route("1,2;3,4", "walking")["disabled"] is True


def test_provider_honors_long_retry_after(monkeypatch):
    import urllib.error
    from email.utils import formatdate
    import time
    import public_apis

    for header in ("120", formatdate(time.time() + 120, usegmt=True)):
        # Independent header-format scenario; cross-request behavior has its own test.
        monkeypatch.setattr(public_apis, "_HOST_COOLDOWN_UNTIL", {})
        calls = []
        waits = []

        def limited(*args, **kwargs):
            calls.append(1)
            raise urllib.error.HTTPError(
                "https://api.open-meteo.com/v1/forecast", 429,
                "rate limited", {"Retry-After": header}, None)

        monkeypatch.setattr(public_apis.urllib.request, "urlopen", limited)
        monkeypatch.setattr(public_apis.time, "sleep", waits.append)
        result = PROVIDERS["open_meteo"].get("/v1/forecast", max_attempts=3)
        assert result["ok"] is False
        assert result["attempts"] == 1
        assert calls == [1]
        assert waits == []


def test_provider_honors_short_retry_after(monkeypatch):
    import urllib.error
    import public_apis
    monkeypatch.setattr(public_apis, "_HOST_COOLDOWN_UNTIL", {})

    calls = []
    waits = []

    def unavailable(*args, **kwargs):
        calls.append(1)
        code = 503 if len(calls) == 1 else 400
        raise urllib.error.HTTPError(
            "https://api.open-meteo.com/v1/forecast", code,
            "fixture", {"Retry-After": "2"}, None)

    monkeypatch.setattr(public_apis.urllib.request, "urlopen", unavailable)
    monkeypatch.setattr(public_apis.time, "sleep", waits.append)
    result = PROVIDERS["open_meteo"].get("/v1/forecast", max_attempts=3)
    assert result["ok"] is False
    assert result["attempts"] == 2
    assert calls == [1, 1]
    assert waits == [2.0]
