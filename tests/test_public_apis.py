from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from public_apis import PROVIDERS, weather, geocode, air_quality, marine, search_place, route, wikipedia_search, wikidata_search, country


def test_eight_travel_api_groups_registered():
    expected = {"open_meteo","open_meteo_geocoding","open_meteo_air_quality","open_meteo_marine","osm_nominatim","osrm","wikipedia","wikidata","rest_countries"}
    assert expected.issubset(PROVIDERS.keys())


def test_provider_urls_are_https_and_named():
    for p in PROVIDERS.values():
        assert p.base_url.startswith("https://")
        assert p.name


def test_request_builders_expose_normalized_functions():
    for fn in (weather, geocode, air_quality, marine, search_place, route, wikipedia_search, wikidata_search, country):
        assert callable(fn)

def test_route_requests_full_geojson_geometry_in_same_osrm_call(monkeypatch):
    captured = {}

    def fake_get(self, path, params, timeout=4):
        assert self is PROVIDERS["osrm"], "Unexpected provider call in isolated fixture"
        captured.update({"path": path, "params": params, "timeout": timeout})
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
    monkeypatch.setattr(type(PROVIDERS["osrm"]), "get", fake_get)
    result = route("107.0,16.0;107.1,16.1")

    assert captured["path"] == "/route/v1/driving/107.0,16.0;107.1,16.1"
    assert captured["params"]["overview"] == "full"
    assert captured["params"]["geometries"] == "geojson"
    assert captured["params"]["steps"] == "false"
    assert result["data"]["routes"][0]["geometry"]["type"] == "LineString"
    assert len(result["data"]["routes"][0]["geometry"]["coordinates"]) == 2
