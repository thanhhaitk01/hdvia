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


def test_external_world_agent_cannot_self_grant_live_tool(monkeypatch):
    client = hdvia_app.app.test_client()
    monkeypatch.setattr(hdvia_app, "_open_api_auth", lambda: "api-owner")
    monkeypatch.setenv("HDVIA_AGENT_LIVE_EXECUTION", "1")
    monkeypatch.delenv("HDVIA_AGENT_ALLOWED_TOOLS", raising=False)
    response = client.post(
        "/api/v1/external-world/agent/execute",
        json={"tool": "arbitrary.write", "provider": "demo", "resource": "/", "allowed_tools": ["arbitrary.write"], "dry_run": False},
    )
    assert response.status_code == 403
    assert response.get_json()["ok"] is False
    assert "cấp quyền" in response.get_json()["error"]

def test_external_world_agent_uses_server_allowlist(monkeypatch):
    client = hdvia_app.app.test_client()
    monkeypatch.setattr(hdvia_app, "_open_api_auth", lambda: "api-owner")
    monkeypatch.setenv("HDVIA_AGENT_LIVE_EXECUTION", "1")
    monkeypatch.setenv("HDVIA_AGENT_ALLOWED_TOOLS", "safe.write")
    monkeypatch.setattr(
        hdvia_app.external_agent,
        "execute",
        lambda **kwargs: {"ok": True, "dry_run": False, "tool": kwargs["tool"]},
    )
    response = client.post(
        "/api/v1/external-world/agent/execute",
        json={"tool": "safe.write", "provider": "demo", "resource": "/", "allowed_tools": ["safe.write"], "dry_run": False},
    )
    assert response.status_code == 200
    assert response.get_json()["ok"] is True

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


def test_external_world_admin_session_can_reach_protected_routes(monkeypatch):
    client = hdvia_app.app.test_client()
    monkeypatch.setattr(
        hdvia_app,
        "current_user",
        lambda: {"id": 1, "role": "ADMIN", "status": "ACTIVE"},
    )
    monkeypatch.setattr(
        hdvia_app.external_world,
        "connect",
        lambda provider: {"ok": True, "provider": provider},
    )
    monkeypatch.setattr(
        hdvia_app.external_world,
        "disconnect",
        lambda provider: {"ok": True, "provider": provider},
    )

    class PullResult:
        ok = True
        provider = "demo"
        direction = "pull"
        records_read = 1
        records_written = 1
        skipped = 0
        error = None
        trace_id = "test-pull"

    class PushResult:
        ok = True
        provider = "demo"
        direction = "push"
        records_written = 1
        error = None
        trace_id = "test-push"

    monkeypatch.setattr(hdvia_app.external_sync, "pull", lambda *args, **kwargs: PullResult())
    monkeypatch.setattr(hdvia_app.external_sync, "push", lambda *args, **kwargs: PushResult())

    responses = (
        client.post("/api/v1/external-world/provider/demo/connect"),
        client.post("/api/v1/external-world/provider/demo/disconnect"),
        client.get("/api/v1/external-world/agent/audit"),
        client.post(
            "/api/v1/external-world/sync/pull",
            json={"provider": "demo", "resource": "/"},
        ),
        client.post(
            "/api/v1/external-world/sync/push",
            json={"provider": "demo", "resource": "/", "records": []},
        ),
    )
    assert [response.status_code for response in responses] == [200, 200, 200, 200, 200]
    assert all(response.get_json().get("ok") is True for response in responses)


def test_super_admin_session_can_reach_external_world_protected_routes(monkeypatch):
    client = hdvia_app.app.test_client()
    monkeypatch.setattr(
        hdvia_app,
        "current_user",
        lambda: {"id": 2, "role": "SUPER_ADMIN", "status": "ACTIVE"},
    )
    monkeypatch.setattr(
        hdvia_app.external_world,
        "connect",
        lambda provider: {"ok": True, "provider": provider},
    )
    monkeypatch.setattr(
        hdvia_app.external_world,
        "disconnect",
        lambda provider: {"ok": True, "provider": provider},
    )

    class PullResult:
        ok = True
        provider = "demo"
        direction = "pull"
        records_read = 0
        records_written = 0
        skipped = 0
        error = None
        trace_id = "test-super-pull"

    class PushResult:
        ok = True
        provider = "demo"
        direction = "push"
        records_written = 0
        error = None
        trace_id = "test-super-push"

    monkeypatch.setattr(hdvia_app.external_sync, "pull", lambda *args, **kwargs: PullResult())
    monkeypatch.setattr(hdvia_app.external_sync, "push", lambda *args, **kwargs: PushResult())

    assert client.post("/api/v1/external-world/provider/demo/connect").status_code == 200
    assert client.post("/api/v1/external-world/provider/demo/disconnect").status_code == 200
    assert client.get("/api/v1/external-world/agent/audit").status_code == 200
    assert client.post(
        "/api/v1/external-world/sync/pull",
        json={"provider": "demo", "resource": "/"},
    ).status_code == 200
    assert client.post(
        "/api/v1/external-world/sync/push",
        json={"provider": "demo", "resource": "/", "records": []},
    ).status_code == 200
