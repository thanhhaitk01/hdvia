import sqlite3
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

import app as hdvia


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    path = tmp_path / "watch.db"

    def connect():
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        return conn

    conn = connect()
    conn.executescript("""
        CREATE TABLE weather_watch_points(id INTEGER PRIMARY KEY, name TEXT, lat REAL,
            lon REAL, latest_weather_json TEXT, last_checked_at TEXT, updated_at TEXT, active INTEGER);
        INSERT INTO weather_watch_points VALUES (1,'Hội An',15.88,108.33,'[{"verified": true}]',
            '2000-01-01T00:00:00Z','2000-01-01T00:00:00Z',1);
        CREATE TABLE knowledge_update_jobs(id INTEGER PRIMARY KEY, question TEXT, place TEXT,
            domain TEXT, status TEXT, attempts INTEGER, last_error TEXT, updated_at TEXT);
        CREATE TABLE knowledge_candidates(job_id INTEGER UNIQUE, question TEXT, place TEXT,
            domain TEXT, payload_json TEXT, status TEXT, created_at TEXT, updated_at TEXT);
        INSERT INTO knowledge_update_jobs VALUES (1,'fixture','Hội An','TOURISM',
            'PENDING',0,'','2000-01-01T00:00:00Z');
        INSERT INTO knowledge_update_jobs VALUES (2,'stale','Hội An','TOURISM',
            'RUNNING',1,'','2000-01-01T00:00:00Z');
    """)
    conn.close()
    from persistent_db import PersistentConnection
    monkeypatch.setattr(hdvia, "db", lambda: PersistentConnection(str(path), backend="sqlite"))
    monkeypatch.setenv("HDVIA_SELF_UPDATE_CRON_TOKEN", "fixture")
    monkeypatch.setenv("HDVIA_WEATHER_WATCH_TOKEN", "fixture")
    return connect


def post(path):
    with hdvia.app.test_request_context(path, method="POST", json={"limit": 1},
                                        headers={"Authorization": "Bearer fixture"}):
        return hdvia.app.make_response(hdvia.app.view_functions[hdvia.request.endpoint]()).get_json()


@pytest.mark.parametrize("day_count", [0, 3, 7])
def test_weather_keeps_last_verified_forecast(isolated_db, monkeypatch, day_count):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    rows = [{"date": str(datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date() + timedelta(days=i)), "code": 0,
             "tmin": 20, "tmax": 25, "rain": 0, "wind": 8} for i in range(day_count)]
    monkeypatch.setattr(hdvia.engine, "weather_provider", lambda _: rows)
    result = post("/api/v1/weather-watch/refresh")
    assert result["ok"] is (day_count == 7)
    with isolated_db() as c:
        stored = c.execute("SELECT latest_weather_json FROM weather_watch_points").fetchone()[0]
    assert ('"verified": true' in stored) is (day_count != 7)


def test_self_update_claim_hold_and_checkpoint(isolated_db, monkeypatch):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    entered, release = threading.Event(), threading.Event()
    path = "/api/v1/self-update/run"
    results = []

    def enrich(**kwargs):
        entered.set()
        assert release.wait(4)
        return {"ok": True, "candidate": {"content": "fixture"}}

    monkeypatch.setattr(hdvia.self_update_engine, "enrich", enrich)
    worker = threading.Thread(target=lambda: results.append(post(path)))
    worker.start()
    try:
        assert entered.wait(4)
        assert post(path)["count"] == 0
    finally:
        release.set()
        worker.join(4)
    assert results[0]["held"] == 1
    assert results[0]["processed"][0]["candidate_stored"] is True
    assert post(path)["count"] == 0
    with isolated_db() as c:
        jobs = c.execute("SELECT status, attempts FROM knowledge_update_jobs ORDER BY id").fetchall()
        assert [tuple(job) for job in jobs] == [("CANDIDATE", 1), ("HOLD", 1)]
        assert c.execute("SELECT count(*) FROM knowledge_candidates").fetchone()[0] == 1


def test_same_name_geocodes_do_not_select_first_result(monkeypatch):
    def ambiguous(_):
        return {"ok": True, "data": {"results": [
            {"name": "An Bình", "latitude": lat, "longitude": lon, "country_code": "VN"}
            for lat, lon in [(10, 105), (16, 108)]
        ]}}

    monkeypatch.setattr(hdvia.OPEN_API_ADAPTER, "geocode", ambiguous)
    with hdvia.app.test_request_context("/api/v1/place-image?name=An+Bình"):
        response, status = hdvia.place_image_api()
    assert status == 404 and response.get_json()["image_url"] is None


def test_image_resolver_rejects_same_name_entity_with_far_coordinates():
    from unittest.mock import Mock

    from image_entity_resolution import VerifiedImageResolver

    adapter = Mock(live_image_vision=False)
    adapter.wikidata_entity.return_value = {"ok": True, "data": {"entities": {"Q1": {"claims": {
        "P625": [{"mainsnak": {"datavalue": {"value": {"latitude": 10, "longitude": 108}}}}],
        "P18": [{"mainsnak": {"datavalue": {"value": "An Binh.jpg"}}}],
    }}}}}
    adapter.image.return_value = {"data": {"query": {"pages": {"1": {
        "title": "File:An Bình.jpg",
        "coordinates": [{"lat": 10, "lon": 108}],
        "imageinfo": [{"url": "https://example.invalid/wrong.jpg",
                       "extmetadata": {"LicenseShortName": {"value": "CC BY 4.0"}}}],
    }}}}}
    adapter.image_geosearch.return_value = {"data": {}}
    result = VerifiedImageResolver(adapter).resolve(
        "An Bình", entity={"wikidata": {"id": "Q1"}}, lat=16, lon=108, require_geography=True
    )
    assert result["ok"] is False and result["image_url"] is None
    adapter.image_exact.assert_not_called()
    adapter.verify_image.assert_not_called()


@pytest.mark.parametrize("stop", [None, "", "false", "1"])
def test_self_update_requires_affirmative_stop_release(isolated_db, monkeypatch, stop):
    if stop is None:
        monkeypatch.delenv("HDVIA_AUTOMATION_STOP", raising=False)
    else:
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP", stop)
    def forbidden(*args, **kwargs):
        pytest.fail("Stopped self-update touched a dependency")
    monkeypatch.setattr(hdvia, "db", forbidden)
    monkeypatch.setattr(hdvia.self_update_engine, "enrich", forbidden)
    assert post("/api/v1/self-update/run")["status"] == "HOLD_DISABLED"


def test_self_update_keeps_existing_candidate_when_job_identity_conflicts(isolated_db, monkeypatch):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    monkeypatch.setattr(hdvia.self_update_engine, "enrich", lambda **kw: {"ok": True, "candidate": {"new": True}})
    with isolated_db() as db:
        db.execute("INSERT INTO knowledge_candidates(job_id,payload_json) VALUES (1,'{}')")
    result = post("/api/v1/self-update/run")
    assert result["status"] == "HOLD_RECONCILE"
    assert result["processed"] == [{"id": 1, "status": "HOLD", "candidate_stored": False}]
    with isolated_db() as db:
        assert db.execute("SELECT payload_json FROM knowledge_candidates WHERE job_id=1").fetchone()[0] == "{}"
        assert db.execute("SELECT last_error FROM knowledge_update_jobs WHERE id=1").fetchone()[0] == "CANDIDATE_CONFLICT"



def test_self_update_holds_attempt_if_stop_changes_during_enrichment(isolated_db, monkeypatch):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    def enrich(**kwargs):
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
        return {"ok": True, "candidate": {"content": "synthetic"}}
    monkeypatch.setattr(hdvia.self_update_engine, "enrich", enrich)
    result = post("/api/v1/self-update/run")
    assert result["status"] == "HOLD_DISABLED"
    assert result["processed"] == [{"id": 1, "status": "HOLD", "candidate_stored": False}]
    with isolated_db() as db:
        assert db.execute("SELECT count(*) FROM knowledge_candidates").fetchone()[0] == 0
        assert db.execute("SELECT last_error FROM knowledge_update_jobs WHERE id=1").fetchone()[0] == "HOLD_AUTOMATION_STOPPED"


@pytest.mark.parametrize(("code", "reason"), [(429, "HOLD_PROVIDER_THROTTLED"), (503, "HOLD_PROVIDER_RESULT_UNCERTAIN"), (None, "HOLD_PROVIDER_RESULT_UNCERTAIN")])
def test_self_update_pauses_further_dispatch_after_uncertain_attempt(isolated_db, monkeypatch, code, reason):
    from self_update_queue import run_update_queue

    calls = []
    with isolated_db() as db:
        db.execute("UPDATE knowledge_update_jobs SET status='PENDING', attempts=0 WHERE id=2")

    def enrich(**kwargs):
        calls.append(kwargs["question"])
        return {"ok": False, "gateway": {"attempts": [{"sent": True, "http_status": code}]}}

    result = run_update_queue(hdvia.db, enrich, 2, enabled=lambda: True, now=hdvia.now, require_postgres=False)
    assert result["status"] == "HOLD_RECONCILE" and calls == ["fixture"]
    with isolated_db() as db:
        assert [tuple(r) for r in db.execute(
            "SELECT status,last_error FROM knowledge_update_jobs ORDER BY id"
        )] == [("HOLD", reason), ("PENDING", "")]
