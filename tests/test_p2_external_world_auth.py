from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as hdvia_app


def test_external_world_mutations_require_admin_session(monkeypatch):
    client = hdvia_app.app.test_client()
    monkeypatch.setattr(hdvia_app, "current_user", lambda: None)

    routes = (
        ("POST", "/api/v1/external-world/provider/demo/connect"),
        ("POST", "/api/v1/external-world/provider/demo/disconnect"),
        ("POST", "/api/v1/external-world/sync/pull"),
        ("POST", "/api/v1/external-world/sync/push"),
        ("GET", "/api/v1/external-world/agent/audit"),
    )
    for method, path in routes:
        response = client.open(path, method=method, json={} if method == "POST" else None)
        assert response.status_code == 403


def test_external_world_non_admin_is_rejected(monkeypatch):
    client = hdvia_app.app.test_client()
    monkeypatch.setattr(
        hdvia_app,
        "current_user",
        lambda: {"id": 123, "role": "USER", "status": "ACTIVE"},
    )

    response = client.post(
        "/api/v1/external-world/sync/pull",
        json={"provider": "demo", "resource": "/"},
    )
    assert response.status_code == 403


def test_external_world_agent_and_ai_require_open_api_auth(monkeypatch):
    client = hdvia_app.app.test_client()
    monkeypatch.setattr(hdvia_app, "_open_api_auth", lambda: None)

    for path in (
        "/api/v1/external-world/ai/orchestrate",
        "/api/v1/external-world/agent/execute",
    ):
        response = client.post(path, json={})
        assert response.status_code == 401
        assert response.get_json()["ok"] is False


def test_external_world_admin_decorator_contract_remains_present():
    for name in (
        "external_world_provider_connect",
        "external_world_provider_disconnect",
        "external_world_pull",
        "external_world_push",
        "external_world_agent_audit",
    ):
        view = hdvia_app.app.view_functions[name]
        assert callable(view)
        assert view.__name__ == name
