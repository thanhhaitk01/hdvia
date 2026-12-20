from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest

import app as hdvia


def program(intent="ITINERARY"):
    return {"intent": intent, "title": "Tour fixture", "places": [{"name": "Huế"}],
            "days": [{"day": 1, "places": ["Huế"]}], "answer": "Kết quả fixture"}


@pytest.fixture
def qa(tmp_path, monkeypatch):
    monkeypatch.setattr(hdvia, "DB", str(tmp_path / "qa.sqlite3"))
    hdvia.init_db()
    c = hdvia.db()
    for uid in (101, 102):
        c.execute("INSERT INTO users(id,name,email,role,created_at) VALUES(?,?,?,?,?)",
                  (uid, "Fixture", f"{uid}@example.invalid", "ADMIN", hdvia.now()))
    c.execute("""INSERT INTO weather_watch_points
                 (name,lat,lon,latest_weather_json,created_at,updated_at) VALUES(?,?,?,?,?,?)""",
              ("Huế", 16, 108, '[{"retained":true}]', hdvia.now(), hdvia.now()))
    c.commit()
    c.close()
    monkeypatch.setenv("HDVIA_WEATHER_WATCH_TOKEN", "fixture")

    def client(uid=101):
        browser = hdvia.app.test_client()
        with hdvia.app.test_request_context():
            hdvia.establish_session({"id": uid, "session_version": 1, "name": "Fixture",
                                     "role": "ADMIN", "status": "ACTIVE"})
            token = hdvia.csrf_token()
            cookie = dict(hdvia.session)
        with browser.session_transaction() as session:
            session.update(cookie)
        return browser, token

    return client


def chat(browser, csrf, request_id, message="Lập tour Huế"):
    return browser.post("/api/v1/conversation", headers={"X-CSRF-Token": csrf},
                        json={"message": message, "request_id": request_id})


def journey_count():
    c = hdvia.db()
    try:
        return c.execute("SELECT COUNT(*) FROM journeys").fetchone()[0]
    finally:
        c.close()


@pytest.mark.parametrize("case", ["today", "stale", "future", "temperature", "rain", "wind", "rain_over_100"])
def test_weather_watch_preserves_cache_for_invalid_vietnam_forecast(qa, monkeypatch, case):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            stamp = cls(2026, 12, 10, 18, tzinfo=timezone.utc)
            return stamp.astimezone(tz) if tz else stamp.replace(tzinfo=None)

    monkeypatch.setattr(hdvia, "datetime", Clock)
    first = Clock(2026, 12, 11).date() + timedelta(days={"stale": -1, "future": 1}.get(case, 0))
    rows = [{"date": str(first + timedelta(days=i)), "code": 0,
             "tmin": 20, "tmax": 25, "rain": 0, "wind": 8} for i in range(7)]
    rows[-1].update({"temperature": {"tmin": 26}, "rain": {"rain": -1},
                     "wind": {"wind": -1}, "rain_over_100": {"rain": 101}}.get(case, {}))
    monkeypatch.setattr(hdvia.engine, "weather_provider", lambda _: rows)
    result = hdvia.app.test_client().post("/api/v1/weather-watch/refresh",
                                          headers={"Authorization": "Bearer fixture"}).get_json()
    c = hdvia.db()
    try:
        stored = c.execute("SELECT latest_weather_json FROM weather_watch_points").fetchone()[0]
    finally:
        c.close()
    assert result["ok"] is (case == "today")
    assert ('"retained"' in stored) is (case != "today")


def test_chat_retry_after_commit_is_scoped(qa, monkeypatch):
    browser, csrf = qa()
    analyze = Mock(side_effect=lambda *a, **kw: (program(), None))
    monkeypatch.setattr(hdvia, "_ai_query_analyze", analyze)
    request_id = str(uuid4())
    # The handler committed, but the caller never observed the first reply.
    first = chat(browser, csrf, request_id).get_json()
    retry = chat(browser, csrf, request_id).get_json()
    assert retry["workspace"]["journey_id"] == first["workspace"]["journey_id"]
    assert journey_count() == 1 and analyze.call_count == 1
    assert chat(browser, csrf, request_id, "Lập tour Hội An").status_code == 409
    assert chat(browser, csrf, str(uuid4())).status_code == 200
    other_session, other_csrf = qa()
    assert chat(other_session, other_csrf, request_id).status_code == 200
    other_user, other_csrf = qa(102)
    assert chat(other_user, other_csrf, request_id).status_code == 200
    assert journey_count() == 4


@pytest.mark.parametrize("intent", ["HISTORY", "WEATHER", "ITINERARY"])
def test_legacy_query_only_saves_tour_and_uses_explicit_scope(qa, monkeypatch, intent):
    browser, csrf = qa()
    query = {"HISTORY": "Lịch sử Huế", "WEATHER": "Thời tiết hôm nay", "ITINERARY": "Lập tour Huế"}[intent]
    analyze = Mock(return_value=(program(intent), None))
    monkeypatch.setattr(hdvia, "_ai_query_analyze", analyze)
    response = browser.post("/journey", data={"query": query, "csrf_token": csrf})
    assert response.status_code == 200
    assert journey_count() == int(intent == "ITINERARY")
    analyze.assert_called_once_with(query, chat_context={})


@pytest.mark.parametrize("form", [{"query": "Thời tiết Huế <hôm nay>"},
                                 {"title": "Tour Huế", "itinerary": "Ngày 1: Huế", "start_date": "2026-12-11"}])
def test_legacy_fallback_preserves_input_and_csrf(qa, monkeypatch, form):
    browser, csrf = qa()
    monkeypatch.setattr(hdvia, "_ai_query_analyze", Mock(return_value=(None, "fixture")))
    monkeypatch.setattr(hdvia, "_safe_journey_analyze", Mock(return_value=(None, "fixture")))
    original = hdvia.render_template

    def broken_template(name, **kw):
        if name == "journey.html":
            raise ValueError("fixture")
        return original(name, **kw)

    monkeypatch.setattr(hdvia, "render_template", broken_template)
    response = browser.post("/journey", data={**form, "csrf_token": csrf})
    page = response.get_data(as_text=True)
    assert "name='csrf_token'" in page and csrf in page
    assert all(key in page and value.replace("<", "&lt;").replace(">", "&gt;") in page
               for key, value in form.items())
    assert browser.post("/journey", data=form).status_code == 400


def test_revocation_during_legacy_analysis_does_not_save(qa, monkeypatch):
    browser, csrf = qa()

    def analyze(*args, **kwargs):
        c = hdvia.db()
        c.execute("UPDATE users SET session_version=2 WHERE id=101")
        c.commit()
        c.close()
        return program(), None

    monkeypatch.setattr(hdvia, "_ai_query_analyze", analyze)
    assert browser.post("/journey", data={"query": "Lập tour Huế", "csrf_token": csrf}).status_code == 302
    assert journey_count() == 0


def test_concurrent_chat_retries_share_one_journey(qa, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    browser_a, csrf = qa()
    browser_b = hdvia.app.test_client()
    cookie_name = hdvia.app.config["SESSION_COOKIE_NAME"]
    browser_b.set_cookie(cookie_name, browser_a.get_cookie(cookie_name).value)
    both_analyzing = Barrier(2, timeout=5)

    def analyze(*args, **kwargs):
        both_analyzing.wait()
        return program(), None

    monkeypatch.setattr(hdvia, "_ai_query_analyze", analyze)
    key = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(chat, browser, csrf, key) for browser in (browser_a, browser_b)]
    responses = [request.result() for request in requests]
    assert [response.status_code for response in responses] == [200, 200]
    ids = {response.get_json()["workspace"]["journey_id"] for response in responses}
    assert len(ids) == 1 and None not in ids and journey_count() == 1


def test_unrelated_chat_reply_retains_authorized_tour(qa, monkeypatch):
    browser, csrf = qa()
    weather={**program("WEATHER"),"places":[{"name":"Hội An"}],
             "subjects":[{"name":"Hội An","entity_id":"dst:hoi-an","entity_type":"DESTINATION"}]}
    monkeypatch.setattr(hdvia, "_ai_query_analyze", Mock(side_effect=[(program(), None), (weather, None)]))
    created = chat(browser, csrf, str(uuid4())).get_json()
    response = browser.post("/api/v1/conversation", headers={"X-CSRF-Token": csrf},
                            json={"message": "Thời tiết Hội An", "context_token": created["context_token"]})
    payload = response.get_json()
    assert response.status_code == 200 and payload["ok"]
    assert payload["replace_workspace"] is False
    from chat_context import read_context
    before=read_context(hdvia.app.secret_key,created["context_token"],101,1)
    after=read_context(hdvia.app.secret_key,payload["context_token"],101,1)
    assert before["journey_id"] == after["journey_id"] == created["workspace"]["journey_id"]
    assert after["subjects"]==["Hội An"] and after["intent"]=="WEATHER"
    assert after["subject_refs"]==weather["subjects"]
    assert not read_context(hdvia.app.secret_key,payload["context_token"],102,1)
    assert not read_context(hdvia.app.secret_key,payload["context_token"],101,2)
    assert journey_count() == 1


def test_old_chat_receipt_does_not_reopen_expired_context(qa, monkeypatch):
    browser, csrf = qa()
    monkeypatch.setattr(hdvia, "_ai_query_analyze", Mock(return_value=(program(), None)))
    key = str(uuid4())
    first = chat(browser, csrf, key).get_json()
    assert first["context_token"]
    c = hdvia.db()
    c.execute("UPDATE journeys SET created_at='2000-01-01T00:00:00Z'")
    c.commit()
    c.close()
    replay = chat(browser, csrf, key).get_json()
    assert replay["workspace"]["journey_id"] == first["workspace"]["journey_id"]
    assert replay["context_token"] == "" and journey_count() == 1


def test_legacy_itinerary_form_still_saves_program(qa, monkeypatch):
    browser, csrf = qa()
    analyze = Mock(return_value=(program(), None))
    monkeypatch.setattr(hdvia, "_safe_journey_analyze", analyze)
    monkeypatch.setattr(hdvia, "_destination_context_for_places", Mock(return_value=[]))
    submitted = {"title": "Tour Huế", "itinerary": "Ngày 1: Huế", "start_date": "2026-12-11",
                 "csrf_token": csrf}
    assert browser.post("/journey", data=submitted).status_code == 200
    assert journey_count() == 1
    analyze.assert_called_once_with("Tour Huế", "Ngày 1: Huế", start_date="2026-12-11")
