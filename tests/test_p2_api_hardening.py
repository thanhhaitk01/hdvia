from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as hdvia_app


def test_public_api_guard_rejects_malformed_numeric_query(monkeypatch):
    hdvia_app.PUBLIC_API_RATE.clear()
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(
        hdvia_app.OPEN_API_ADAPTER,
        "weather",
        lambda *args, **kwargs: {"ok": True, "unexpected": True},
    )
    client = hdvia_app.app.test_client()
    response = client.get("/api/v1/public-api/weather?lat=not-a-number&lon=108&days=7")
    assert response.status_code == 400
    assert response.get_json()["ok"] is False


def test_public_api_guard_limits_provider_fanout(monkeypatch):
    hdvia_app.PUBLIC_API_RATE.clear()
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(
        hdvia_app.OPEN_API_ADAPTER,
        "geocode",
        lambda *args, **kwargs: {"ok": True, "results": []},
    )
    client = hdvia_app.app.test_client()
    for _ in range(60):
        assert client.get("/api/v1/public-api/geocode?q=Da%20Nang").status_code == 200
    blocked = client.get("/api/v1/public-api/geocode?q=Da%20Nang")
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "60"


def test_expensive_knowledge_enrichment_has_tighter_quota(monkeypatch):
    hdvia_app.PUBLIC_API_RATE.clear()
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(
        hdvia_app.SmartKnowledgeAcquirer,
        "acquire",
        lambda self, name: {"ok": True, "name": name, "results": []},
    )
    client = hdvia_app.app.test_client()
    for _ in range(6):
        assert client.get("/api/v1/knowledge/enrich?q=Hue").status_code == 200
    assert client.get("/api/v1/knowledge/enrich?q=Hue").status_code == 429
