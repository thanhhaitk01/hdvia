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


def test_open_api_active_key_authorizes_and_updates_last_used(monkeypatch):
    hdvia_app._runtime_initialized = True
    client = hdvia_app.app.test_client()
    raw_key = "hdvia_test_active_key"
    owner_id = 321
    class FakeCursor:
        def __init__(self, row):
            self.row = row
        def fetchone(self):
            return self.row
    class FakeConnection:
        def __init__(self):
            self.last_used_at = None
        def execute(self, sql, params):
            if "SELECT id,owner_id FROM api_keys" in sql:
                return FakeCursor({"id": 7, "owner_id": owner_id})
            if "UPDATE api_keys SET last_used_at" in sql:
                self.last_used_at = params[0]
                return FakeCursor(None)
            raise AssertionError(f"Unexpected SQL: {sql}")
        def commit(self):
            pass
        def close(self):
            pass
    fake_db = FakeConnection()
    monkeypatch.setattr(hdvia_app, "db", lambda: fake_db)
    monkeypatch.setattr(hdvia_app, "current_user", lambda: None)
    monkeypatch.setattr(hdvia_app, "hash_key", lambda raw: "digest")
    response = client.get("/api/v1/openapi/status", headers={"X-HDVia-Key": raw_key})
    assert response.status_code == 200
    assert response.get_json()["ok"] is True
    assert fake_db.last_used_at


def test_open_api_invalid_key_returns_401(monkeypatch):
    hdvia_app._runtime_initialized = True
    client = hdvia_app.app.test_client()
    class FakeConnection:
        def execute(self, sql, params):
            return type("Cursor", (), {"fetchone": lambda self: None})()
        def close(self):
            pass
    monkeypatch.setattr(hdvia_app, "db", lambda: FakeConnection())
    monkeypatch.setattr(hdvia_app, "current_user", lambda: None)
    response = client.get("/api/v1/openapi/status", headers={"X-HDVia-Key": "hdvia_invalid"})
    assert response.status_code == 401
    assert response.get_json()["ok"] is False


def test_open_api_inactive_key_returns_401(monkeypatch):
    hdvia_app._runtime_initialized = True
    client = hdvia_app.app.test_client()
    class FakeConnection:
        def execute(self, sql, params):
            assert "status='ACTIVE'" in sql
            return type("Cursor", (), {"fetchone": lambda self: None})()
        def close(self):
            pass
    monkeypatch.setattr(hdvia_app, "db", lambda: FakeConnection())
    monkeypatch.setattr(hdvia_app, "current_user", lambda: None)
    response = client.get("/api/v1/openapi/status", headers={"X-HDVia-Key": "hdvia_inactive"})
    assert response.status_code == 401
    assert response.get_json()["ok"] is False


def test_open_api_session_fallback_works_without_key(monkeypatch):
    hdvia_app._runtime_initialized = True
    client = hdvia_app.app.test_client()
    monkeypatch.setattr(hdvia_app, "current_user", lambda: {"id": 654, "role": "USER"})
    response = client.get("/api/v1/openapi/status")
    assert response.status_code == 200
    assert response.get_json()["ok"] is True


def test_open_api_invalid_key_does_not_fall_back_to_session(monkeypatch):
    hdvia_app._runtime_initialized = True
    client = hdvia_app.app.test_client()
    class FakeConnection:
        def execute(self, sql, params):
            return type("Cursor", (), {"fetchone": lambda self: None})()
        def close(self):
            pass
    monkeypatch.setattr(hdvia_app, "db", lambda: FakeConnection())
    monkeypatch.setattr(hdvia_app, "current_user", lambda: {"id": 654, "role": "USER"})
    response = client.get("/api/v1/openapi/status", headers={"X-HDVia-Key": "hdvia_invalid"})
    assert response.status_code == 401
    assert response.get_json()["ok"] is False


def test_open_api_catalog_matches_registered_routes():
    catalog = hdvia_app.OPEN_API_CATALOG
    registered = {}
    for rule in hdvia_app.app.url_map.iter_rules():
        methods = sorted(method for method in rule.methods if method not in {"HEAD", "OPTIONS"})
        registered.setdefault(rule.rule, set()).update(methods)

    missing = [
        f"{method} {path}"
        for path, method in catalog.items()
        if method not in registered.get(path, set())
    ]
    assert not missing, f"Open API catalog routes are not registered: {missing}"


def test_journey_api_requires_browser_session():
    client = hdvia_app.app.test_client()
    monkeypatch = None
    response = client.post(
        "/api/v1/journey/analyze",
        json={"itinerary": "Đà Nẵng - Hội An - Huế"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_open_api_copilot_accepts_authenticated_session(monkeypatch):
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(hdvia_app, "current_user", lambda: {"id": 654, "role": "USER"})
    monkeypatch.setattr(
        hdvia_app.copilot_engine,
        "compose",
        lambda **kwargs: {"ok": True, "mode": "copilot", "has_journey": bool(kwargs.get("journey"))},
    )
    client = hdvia_app.app.test_client()
    response = client.post(
        "/api/v1/openapi/copilot",
        json={"journey": {"title": "Đà Nẵng - Hội An"}, "question": "Kiểm tra hành trình"},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["ok"] is True
    assert body["mode"] == "copilot"
    assert body["has_journey"] is True


def test_open_api_agent_accepts_authenticated_session(monkeypatch):
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(hdvia_app, "current_user", lambda: {"id": 654, "role": "USER"})
    monkeypatch.setattr(
        hdvia_app.agent_engine,
        "inspect_tour",
        lambda **kwargs: {"ok": True, "mode": "agent", "has_journey": bool(kwargs.get("journey"))},
    )
    client = hdvia_app.app.test_client()
    response = client.post(
        "/api/v1/openapi/agent/inspect-tour",
        json={"journey": {"title": "Đà Nẵng - Hội An"}},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body["ok"] is True
    assert body["mode"] == "agent"
    assert body["has_journey"] is True


def test_open_api_protected_post_routes_reject_anonymous():
    client = hdvia_app.app.test_client()
    for path, payload in (
        ("/api/v1/openapi/copilot", {"question": "test"}),
        ("/api/v1/openapi/agent/inspect-tour", {"journey": {}}),
    ):
        response = client.post(path, json=payload)
        assert response.status_code == 401
        assert response.get_json()["ok"] is False


def test_public_api_provider_failure_returns_502_instead_of_500(monkeypatch):
    hdvia_app.PUBLIC_API_RATE.clear()
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(hdvia_app.OPEN_API_ADAPTER, "weather", lambda *args, **kwargs: (_ for _ in ()).throw(ConnectionError("provider down")))
    monkeypatch.setattr(hdvia_app.OPEN_API_ADAPTER, "geocode", lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError("timeout")))
    client = hdvia_app.app.test_client()
    weather = client.get("/api/v1/public-api/weather?lat=16&lon=108&days=7")
    geocode = client.get("/api/v1/public-api/geocode?q=Hue")
    assert weather.status_code == 502
    assert geocode.status_code == 502
    assert weather.get_json()["ok"] is False
    assert geocode.get_json()["ok"] is False


def test_public_api_response_size_is_bounded(monkeypatch):
    hdvia_app.PUBLIC_API_RATE.clear()
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(hdvia_app.OPEN_API_ADAPTER, "geocode", lambda *args, **kwargs: {"ok": True, "data": "x" * (1024 * 1024 + 1)})
    client = hdvia_app.app.test_client()
    response = client.get("/api/v1/public-api/geocode?q=Da%20Nang")
    assert response.status_code == 502
    assert response.get_json()["ok"] is False


def test_open_api_catalog_covers_all_public_provider_routes():
    catalog = hdvia_app.OPEN_API_CATALOG
    public_routes = {
        rule.rule: next(iter(method for method in rule.methods if method not in {"HEAD", "OPTIONS"}))
        for rule in hdvia_app.app.url_map.iter_rules()
        if rule.rule.startswith("/api/v1/public-api/") and rule.rule != "/api/v1/public-api/connectivity/"
    }
    missing = [f"{method} {path}" for path, method in public_routes.items() if catalog.get(path) != method]
    assert not missing, f"Public provider routes missing from Open API catalog: {missing}"
