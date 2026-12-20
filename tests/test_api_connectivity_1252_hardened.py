from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_connectivity_route_has_canonical_and_trailing_slash_alias():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    assert '@app.get("/api/v1/public-api/connectivity")' in src
    assert '@app.get("/api/v1/public-api/connectivity/")' in src


def test_connectivity_probe_reports_live_error_and_summary(monkeypatch):
    import api_adapters

    adapter = api_adapters.OpenAPIAdapter()
    adapter.live_routing = False

    def success(*args):
        return {"ok": True}

    def failure(*args):
        return {"ok": False}

    def unexpected_route(*args):
        raise AssertionError("Disabled routing cannot pass a diagnostic probe")

    for name in ("open_meteo_weather", "open_meteo_geocode", "open_meteo_marine",
                 "osm_search_place", "wikipedia_search", "wikidata_search",
                 "sun_times", "wikimedia_image_search"):
        monkeypatch.setattr(api_adapters, name, success)
    monkeypatch.setattr(api_adapters, "open_meteo_air_quality", failure)
    monkeypatch.setattr(api_adapters, "osrm_route", unexpected_route)
    result = adapter.probe_connectivity()
    assert result["checks"]["weather"]["status"] == "LIVE"
    assert result["checks"]["air_quality"]["status"] == "ERROR"
    assert result["checks"]["routing"]["status"] == "DISABLED"
    assert result["summary"] == {"live": 8, "error": 2, "total": 10}


def test_connectivity_probe_covers_nine_provider_groups():
    src = (ROOT / "api_adapters.py").read_text(encoding="utf8")
    for name in ["weather", "geocoding", "routing", "air_quality", "marine", "osm", "wikipedia", "wikidata", "sun"]:
        assert f'"{name}": lambda' in src
