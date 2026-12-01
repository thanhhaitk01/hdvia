from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as hdvia_app


def test_data_core_rejects_invalid_ids():
    client = hdvia_app.app.test_client()
    r = client.get("/api/v1/data-core/context/bad%20id")
    assert r.status_code == 400
    r = client.get("/api/v1/data-core/context/destination/bad%20id")
    assert r.status_code == 400


def test_data_core_context_queries_are_bounded():
    src = Path(ROOT / "app.py").read_text(encoding="utf-8")
    assert "payload_json LIKE ?" in src
    assert "LIMIT 500" in src


def test_data_core_context_returns_404_for_missing_journey():
    hdvia_app.init_db()
    client = hdvia_app.app.test_client()
    r = client.get("/api/v1/data-core/context/not-found-journey")
    assert r.status_code == 404
    body = r.get_json()
    assert body["ok"] is False
    assert body["journey_id"] == "not-found-journey"


def test_data_core_destination_context_returns_404_for_missing_destination():
    hdvia_app.init_db()
    client = hdvia_app.app.test_client()
    r = client.get("/api/v1/data-core/context/destination/not-found-destination")
    assert r.status_code == 404
    body = r.get_json()
    assert body["ok"] is False
    assert body["destination_id"] == "not-found-destination"


def test_data_core_context_declares_bounded_response_contract():
    src = Path(ROOT / "app.py").read_text(encoding="utf-8")
    assert '"bounded":True' in src
    assert '"max_records_per_domain":500' in src
    assert 'ORDER BY id LIMIT 500' in src


def test_data_warehouse_skips_corrupt_payload_instead_of_500(monkeypatch):
    class FakeCursor:
        def fetchall(self):
            return [{"payload_json": '{"name":"Hue"}'}, {"payload_json": "{broken-json"}]
    class FakeConnection:
        def execute(self, sql, params):
            return FakeCursor()
        def close(self):
            pass
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(hdvia_app, "db", lambda: FakeConnection())
    client = hdvia_app.app.test_client()
    response = client.get("/api/v1/data-warehouse/destinations")
    assert response.status_code == 200
    body = response.get_json()
    assert body["count"] == 1
    assert body["malformed_skipped"] == 1


def test_data_core_skips_corrupt_payload_instead_of_500(monkeypatch):
    class FakeCursor:
        def fetchall(self):
            return [{"payload_json": '{"id":"journey-1"}'}, {"payload_json": "not-json"}]
    class FakeConnection:
        def execute(self, sql, params):
            return FakeCursor()
        def close(self):
            pass
    hdvia_app._runtime_initialized = True
    monkeypatch.setattr(hdvia_app, "db", lambda: FakeConnection())
    monkeypatch.setattr(hdvia_app, "resolve_context", lambda records, journey_id=None, destination_id=None: {"journeys": [{"id": journey_id}] if journey_id else [], "destinations": [], "stops": [], "knowledge": [], "media": [], "experiences": [], "guides": [], "relations": []})
    client = hdvia_app.app.test_client()
    response = client.get("/api/v1/data-core/context/journey-1")
    assert response.status_code == 200
    assert response.get_json()["malformed_skipped"] == 1
