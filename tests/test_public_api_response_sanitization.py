"""Runtime contract tests for public API response confidentiality."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module


def test_public_weather_hides_provider_diagnostics(monkeypatch):
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "weather", lambda *a: {
        "ok": True, "provider": "internal_weather_vendor", "status_code": 200,
        "latency_ms": 12.3, "attempts": 2, "fetched_at": "2026-12-06T00:00:00Z",
        "attribution": "Weather data attribution",
        "data": {"daily": {"time": ["2026-12-06"], "temperature_2m_max": [25]}},
    })
    response = app_module.app.test_client().get("/api/v1/public-api/weather?lat=15.88&lon=108.33")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["data"]["daily"]["time"] == ["2026-12-06"]
    assert payload["attribution"] == "Weather data attribution"
    for key in ("provider", "status_code", "latency_ms", "attempts"):
        assert key not in payload


def test_public_weather_failure_is_generic(monkeypatch):
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "weather", lambda *a: {
        "ok": False, "provider": "internal_weather_vendor",
        "error": "secret host and internal stack detail", "error_type": "ConnectionError",
    })
    response = app_module.app.test_client().get("/api/v1/public-api/weather?lat=15.88&lon=108.33")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload == {"ok": False, "message": "Nguồn dữ liệu hiện chưa sẵn sàng. Vui lòng thử lại sau."}


def test_destination_enrichment_sanitizes_nested_provider_errors(monkeypatch):
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "enrich_destination", lambda *a: {
        "ok": True, "query": "Hội An", "sources": ["internal_registry"],
        "coordinates": {"lat": 15.88, "lon": 108.33},
        "weather": {"ok": False, "provider": "secret_provider", "error": "secret"},
        "wikipedia": {"ok": True, "provider": "wikipedia", "status_code": 200,
                      "attribution": "Wikipedia", "data": {"query": {"pages": {}}}},
    })
    response = app_module.app.test_client().get("/api/v1/public-api/destination/enrich?q=H%E1%BB%99i%20An")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["weather"]["ok"] is False
    assert "provider" not in payload["weather"]
    assert "error" not in payload["weather"]
    assert payload["wikipedia"]["attribution"] == "Wikipedia"
    assert "provider" not in payload["wikipedia"]
    assert "sources" not in payload


def test_public_knowledge_enrichment_allowlists_profile(monkeypatch):
    class FakeAcquirer:
        def acquire(self, name):
            return {"ok": True, "profile": {
                "name": name, "canonical_name": name,
                "coordinates": {"lat": 15.88, "lon": 108.33},
                "knowledge_blocks": [{"title": "Di sản", "extract": "Thông tin", "source": "Wikipedia"}],
                "sources": ["internal_provider"], "source_assessments": [{"secret": True}],
                "web_sources": [{"provider": "internal"}], "entity_resolution": {"resolved_by": "private"},
                "acquirer_version": "internal-version",
            }}
    monkeypatch.setattr(app_module, "SmartKnowledgeAcquirer", FakeAcquirer)
    response = app_module.app.test_client().get("/api/v1/knowledge/enrich?q=H%E1%BB%99i%20An")
    assert response.status_code == 200
    profile = response.get_json()["profile"]
    assert profile["knowledge_blocks"][0]["source"] == "Wikipedia"
    for key in ("sources", "source_assessments", "web_sources", "entity_resolution", "acquirer_version"):
        assert key not in profile


def test_public_knowledge_image_uses_the_same_rights_and_provenance_gate(monkeypatch):
    image = {"ok": True, "image_url": "https://example.invalid/photo.jpg", "title": "Điểm QA",
             "source_url": "https://example.invalid/photo", "artist": "QA fixture",
             "provenance": {"license": "CC BY 4.0"}, "evidence": {"private": True}}

    class FakeAcquirer:
        def acquire(self, name):
            return {"ok": True, "profile": {"name": name, "representative_image": image}}

    monkeypatch.setattr(app_module, "SmartKnowledgeAcquirer", FakeAcquirer)
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "live_image_vision", False)
    monkeypatch.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "0")
    with app_module.app.test_client() as client:
        def public_image():
            response = client.get("/api/v1/knowledge/enrich", query_string={"q": "Điểm QA"})
            assert response.status_code == 200
            return response.json["profile"]["representative_image"]

        assert public_image() == {"image_url": image["image_url"], "title": image["title"],
                                  "source_url": image["source_url"], "artist": image["artist"],
                                  "license": "CC BY 4.0"}
        with monkeypatch.context() as strict:
            strict.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "1")
            assert public_image() is None
        source = image["source_url"]
        image["source_url"] = "https://"
        assert public_image() is None
        image["source_url"] = source
        image["artist"] = ""
        assert public_image() is None


def test_public_image_response_hides_resolver_internals(monkeypatch):
    class FakeEntityResolver:
        def __init__(self, adapter):
            pass

        def resolve(self, name):
            return {"canonical_name": name, "confidence": "HIGH",
                    "wikidata": {"id": "Q123"}, "resolved_by": "internal_reason"}

    class FakeImageResolver:
        VERSION = "internal-version"

        def __init__(self, adapter):
            pass

        def resolve(self, name, **kwargs):
            return {"ok": True, "name": name, "image_url": "https://example.org/image.jpg",
                    "confidence": "HIGH", "title": "Image", "source": "commons_search",
                    "source_url": "https://commons.wikimedia.org/wiki/File:Image",
                    "artist": "QA fixture creator",
                    "entity_id": "Q123", "evidence": {"private": True},
                    "visual_verification": {"private": True}, "resolver_version": "internal-version",
                    "provenance": {"license": "CC BY-SA 4.0", "retrieved_at": "2026-12-06T00:00:00Z"}}

    monkeypatch.setattr(app_module, "EntityResolver", FakeEntityResolver)
    monkeypatch.setattr(app_module, "VerifiedImageResolver", FakeImageResolver)
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "geocode", lambda *a: {"ok": False})
    response = app_module.app.test_client().get("/api/v1/place-image?name=Hoi%20An")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["source"] == "Wikimedia Commons"
    assert payload["provenance"]["license"] == "CC BY-SA 4.0"
    for key in ("entity_id", "evidence", "visual_verification", "resolver_version", "entity_resolution"):
        assert key not in payload


def test_public_coordinate_endpoints_reject_missing_or_invalid_coordinates(monkeypatch):
    def should_not_call(*args, **kwargs):
        raise AssertionError("provider must not be called for invalid coordinates")
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "air_quality", should_not_call)
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "marine", should_not_call)
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "sun", should_not_call)
    client = app_module.app.test_client()
    for path in (
        "/api/v1/public-api/air-quality",
        "/api/v1/public-api/marine?lat=15.8",
        "/api/v1/public-api/sun?lat=999&lon=108.3",
    ):
        response = client.get(path)
        assert response.status_code == 400
        assert response.get_json()["code"] == "INVALID_COORDINATES"


def test_public_search_endpoints_reject_missing_query_and_bad_limits(monkeypatch):
    def should_not_call(*args, **kwargs):
        raise AssertionError("search must not be called for invalid input")
    monkeypatch.setattr(app_module, "search_place", should_not_call)
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "osm_search", should_not_call)
    monkeypatch.setattr(app_module, "wikipedia_search", should_not_call)
    monkeypatch.setattr(app_module, "wikidata_search", should_not_call)
    client = app_module.app.test_client()
    for path in (
        "/api/v1/public-api/search-place",
        "/api/v1/public-api/osm?q=HoiAn&limit=abc",
        "/api/v1/public-api/wikipedia?q=HoiAn&limit=0",
        "/api/v1/public-api/wikidata?q=HoiAn&limit=999",
    ):
        response = client.get(path)
        assert response.status_code == 400


def test_public_destination_and_opentripmap_inputs_are_validated(monkeypatch):
    def should_not_call(*args, **kwargs):
        raise AssertionError("provider must not be called for invalid input")
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "enrich_destination", should_not_call)
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "opentripmap_places", should_not_call)
    monkeypatch.setattr(app_module.OPEN_API_ADAPTER, "opentripmap_details", should_not_call)
    client = app_module.app.test_client()
    for path in (
        "/api/v1/public-api/destination/enrich",
        "/api/v1/public-api/destination/enrich?q=HoiAn&lat=15.8",
        "/api/v1/public-api/opentripmap/places?lat=nope&lon=108.3",
        "/api/v1/public-api/opentripmap/places?lat=15.8&lon=108.3&radius=abc",
        "/api/v1/public-api/opentripmap/details",
    ):
        response = client.get(path)
        assert response.status_code == 400
