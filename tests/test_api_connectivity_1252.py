from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from api_adapters import OpenAPIAdapter
from test_conversation_issue59 import chat


def test_connectivity_probe_exists_and_reports_each_live_provider():
    src = (ROOT / 'api_adapters.py').read_text(encoding='utf-8')
    assert 'def probe_connectivity' in src
    expected = {'weather','geocoding','routing','air_quality','marine','osm','wikipedia','wikidata','sun'}
    assert expected <= set(__import__('re').findall(r'"([a-z_]+)": lambda', src))


def test_public_api_health_and_connectivity_routes_exist():
    src = (ROOT / 'app.py').read_text(encoding='utf-8')
    assert '/api/v1/public-api/health' in src
    assert '/api/v1/public-api/connectivity' in src


def test_image_endpoint_reports_provider_failure_instead_of_silent_success(chat, monkeypatch):
    from types import SimpleNamespace
    hd, _ = chat
    monkeypatch.setattr(hd, "EntityResolver", lambda _: SimpleNamespace(
        resolve=lambda name: {"canonical_name": name, "confidence": "UNRESOLVED"}))
    name = "Đà Nẵng"
    client = hd.app.test_client()
    query = {"name": name, "lat": 16.05, "lon": 108.2}

    def unavailable(*args, **kwargs):
        raise OSError("synthetic provider failure")

    monkeypatch.setattr(hd, "VerifiedImageResolver", lambda _: SimpleNamespace(resolve=unavailable))
    failed = client.get("/api/v1/place-image", query_string=query)
    assert failed.status_code == 502
    assert failed.get_json()["ok"] is False
    assert failed.get_json()["image_url"] is None
    assert failed.get_json()["message"]
    assert "synthetic provider failure" not in failed.get_data(as_text=True)

    # HTTP success at a source does not prove the image matches the subject.
    monkeypatch.setattr(hd, "VerifiedImageResolver", lambda _: SimpleNamespace(
        resolve=lambda *a, **k: {"ok": False, "name": name, "image_url": None,
                                  "error": "no_image_result", "provider": "internal"}))
    missing = client.get("/api/v1/place-image", query_string=query)
    assert missing.status_code == 404
    assert missing.get_json()["ok"] is False
    assert missing.get_json()["image_url"] is None
    assert missing.get_json()["message"]
    assert "provider" not in missing.get_json()


def test_air_quality_and_marine_public_routes_use_adapter(chat, monkeypatch):
    hd, _ = chat
    client = hd.app.test_client()
    calls = []
    for route, method in (("air-quality", "air_quality"), ("marine", "marine")):
        def success(lat, lon):
            calls.append((method, lat, lon))
            return {"ok": True, "data": {"fixture": method},
                    "attribution": "Synthetic test source", "provider": "internal"}
        monkeypatch.setattr(hd.OPEN_API_ADAPTER, method, success)
        result = client.get("/api/v1/public-api/" + route,
                            query_string={"lat": 16.05, "lon": 108.2})
        assert result.status_code == 200
        assert calls[-1] == (method, 16.05, 108.2)
        assert result.get_json() == {"ok": True, "data": {"fixture": method},
                                     "attribution": "Synthetic test source"}

        def failure(lat, lon):
            calls.append((method, lat, lon))
            return {"ok": False, "error": "provider_internal_error", "provider": "internal"}
        monkeypatch.setattr(hd.OPEN_API_ADAPTER, method, failure)
        result = client.get("/api/v1/public-api/" + route,
                            query_string={"lat": 16.05, "lon": 108.2})
        assert result.get_json()["ok"] is False
        assert result.get_json()["message"]
        assert "provider" not in result.get_json() and "error" not in result.get_json()
        before = len(calls)
        invalid = client.get("/api/v1/public-api/" + route,
                             query_string={"lat": 999, "lon": 108.2})
        assert invalid.status_code == 400 and len(calls) == before

