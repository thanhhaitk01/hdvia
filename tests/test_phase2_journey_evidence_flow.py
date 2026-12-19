"""Exercise generated evidence through the ordinary conversation and saved-tour path."""
from contextlib import closing
from datetime import datetime, timedelta
from hashlib import sha256
import hmac

import pytest

from tests.test_journey_issue59 import journey_client
from tests.test_reviewed_route_context import CLOCK, DAY, DESTINATION, ORIGIN, RELEASE_PATH, ROUTE, ROUTE_REVIEW_PATH, SOURCE, directory_file, prepared


def test_multiday_journey_preserves_evidence_and_refreshes_narration(journey_client, prepared, tmp_path, monkeypatch):
    import app
    import map_release
    import official_hazard_alerts
    from chat_context import issue_context
    from journey_engine import engine as journey

    third = {"name": "Xóm Mây Giả Lập", "entity_id": "qa:third", "lon": 2.2, "lat": .5}
    points = (ORIGIN, DESTINATION, third)
    review, _ = prepared
    pin = directory_file(tmp_path, ROUTE_REVIEW_PATH, review)
    monkeypatch.setattr(app, "BASE", str(tmp_path))
    monkeypatch.setitem(app.app.config, "HDVIA_MAP_RELEASE_SHA256", review["boundary_sha256"])
    monkeypatch.setitem(app.app.config, "HDVIA_ROUTE_REVIEW_SHA256", pin)
    monkeypatch.setitem(app.app.config, "HDVIA_MAP_TILE_RELEASE_SHA256", "")

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return CLOCK.astimezone(tz) if tz else CLOCK.replace(tzinfo=None)

    monkeypatch.setattr(journey, "datetime", FixedClock)
    monkeypatch.setattr(official_hazard_alerts, "datetime", FixedClock)
    validate_route = map_release.reviewed_route_context
    monkeypatch.setattr(map_release, "reviewed_route_context", lambda *args, **kwargs: validate_route(*args, now=CLOCK, **kwargs))

    def detect(text):
        # Coordinate providers do not supply a reviewed identity. Recognition has
        # to bind it through the ordinary Journey pipeline before leg extraction.
        return [{k: v for k, v in point.items() if k != "entity_id"} for point in points if point["name"] in text]

    def recognize(text):
        return {"ambiguities": [], "entities": [{**point, "is_geographic": True}
                                               for point in points if text == point["name"]]}

    monkeypatch.setattr(app.engine, "detect_places", detect)
    monkeypatch.setattr(journey, "recognize", recognize)
    monkeypatch.setattr(app.engine, "_ordered_route_stops", lambda _: [])
    monkeypatch.setattr(app, "BY_NAME", {"fixture": {"name": "Điểm bên tuyến giả lập", "lat": .5, "lon": .9,
                                                     "history": "UNAPPROVED_CANDIDATE_HISTORY"}})
    monkeypatch.setattr(app, "_destination_context_for_places", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(app.engine, "weather_provider", lambda p: [
        {"date": day, "wind": 10, "rain": 5, "code": 1, "tmin": 20, "tmax": 26}
        for day in (DAY, "2035-06-12") if p["name"] in {ORIGIN["name"], DESTINATION["name"], third["name"]}
    ])
    warning_url = "https://nchmf.gov.vn/synthetic-journey-never-fetch"
    monkeypatch.setattr(official_hazard_alerts, "read_reviewed_snapshot", lambda: {
        "schema_version": 1, "checked_at": CLOCK.isoformat(), "records": [{
            "publisher_id": "nchmf", "source_url": warning_url, "bulletin_id": "SYNTHETIC-ROUTE-ALERT", "revision": 1,
            "issued_at": (CLOCK - timedelta(minutes=5)).isoformat(),
            "valid_from": "2035-06-12T00:00:00+07:00", "valid_to": "2035-06-13T00:00:00+07:00",
            "review_status": "REVIEWED_OFFICIAL_BULLETIN", "status": "ACTIVE",
            "exact_affected_entity_ids": [third["entity_id"]], "hazard_type": "Gió giật giả lập",
            "advice": "Liên hệ điều hành trước khi tiếp tục.", "supersedes_or_cancels": [],
        }],
    })
    calls = []

    def fake_route(coords):
        calls.append(coords)
        segments = [list(map(float, item.split(","))) for item in coords.split(";")]
        return {"ok": True, "provider": "osrm", "freshness": {"state": "CACHE"}, "data": {"routes": [
            {"distance": 1000, "duration": 1200, "geometry": {"type": "LineString", "coordinates": segments}}
        ]}}

    monkeypatch.setattr(journey.OPEN_API_ADAPTER, "route", fake_route)

    raw = (f"Khởi hành 11/06/2035\nNgày 1\n08:00–09:00: Xe {ORIGIN['name']} → {DESTINATION['name']}.\n"
           f"10:00–11:00: Tham quan {DESTINATION['name']}.\nNgày 2\n08:00–09:00: Xe {DESTINATION['name']} → {third['name']}.\n"
           f"10:00–11:00: Tham quan {third['name']}.\nNgày 3\n08:00–09:00: Tham quan {third['name']}.\n"
           f"10:00–11:00: Ăn sáng tại {third['name']}.")
    send, _ = journey_client
    result = send(raw)
    first, second, third_day = result["operations"]["days"]
    leg = first["transfer_segments"][0]
    assert (leg["origin_entity_id"], leg["destination_entity_id"]) == (ORIGIN["entity_id"], DESTINATION["entity_id"])
    assert leg["route_geometry"] == ROUTE and len(calls) == 2
    assert result["itinerary"] == raw and result["feasibility"]["status"] == "REVIEW_REQUIRED"
    saved_route = first["guide_briefing"]["routes"][0]
    assert saved_route["corridor_status"] == "VERIFIED_ADMIN_CROSSINGS"
    assert saved_route["route_evidence"]["crossing_source"] == SOURCE
    assert [x["code"] for x in saved_route["route_evidence"]["crossings"]] == ["QA1", "QA2"]
    assert len(saved_route["route_evidence"]["notices"]) == 3
    assert "route_evidence" not in second["guide_briefing"]["routes"][0]
    assert second["guide_briefing"]["handoff"]["priority_checks"][0].startswith("Cảnh báo chính thức")
    assert "Dừng chặng" in second["guide_briefing"]["handoff"]["conditional_backup"][1]
    assert "Xác nhận điều kiện thực tế" in third_day["guide_briefing"]["handoff"]["conditional_backup"][0]

    with closing(app.db()) as conn:
        saved = conn.execute("SELECT id,user_id FROM journeys ORDER BY id DESC LIMIT 1").fetchone()
    client = app.app.test_client()
    uid = saved["user_id"]
    with client.session_transaction() as session:
        session.update(uid=uid, session_version=1)
    secret = app.app.secret_key
    csrf = hmac.new(secret.encode(), f"hdvia-csrf:{uid}".encode(), sha256).hexdigest()
    token = issue_context(secret, uid, 1, result, saved["id"])

    def followup(question):
        response = client.post("/api/v1/conversation", json={"message": question, "context_token": token},
                               headers={"X-CSRF-Token": csrf})
        assert response.status_code == 200, response.get_json()
        return response.get_json()["result"]

    confirmed = followup("Ngày 1 thuyết minh theo tuyến")
    assert "Xã Lam giả lập → Xã Phong giả lập" in confirmed["answer"]
    assert SOURCE["url"] in confirmed["sources"]
    assert "UNAPPROVED_CANDIDATE_HISTORY" not in confirmed["answer"]
    warnings = followup("Ngày 2 có cảnh báo gì?")
    assert warning_url in warnings["sources"] and SOURCE["url"] not in warnings["sources"]
    (tmp_path / RELEASE_PATH).unlink()
    withdrawn = followup("Ngày 1 thuyết minh theo tuyến")
    assert SOURCE["url"] not in withdrawn.get("sources", [])
    assert "Xã Lam giả lập" not in withdrawn["answer"]
    assert "chưa xác minh" in withdrawn["answer"].lower()
    assert len(calls) == 2


@pytest.mark.parametrize(("freshness", "coords"), [
    ("LIVE", [[.2, .5], [3.2, .5]]),
    ("CACHE", [[1.8, .5], [.2, .5]]),
])
def test_proposed_day_rejects_metrics_from_other_or_reversed_geometry(journey_client, monkeypatch, freshness, coords):
    import app
    from journey_engine import engine as journey

    places = {place["name"]: place for place in (ORIGIN, DESTINATION)}
    monkeypatch.setattr(app.engine, "_exact_place", places.get)
    monkeypatch.setattr(journey.OPEN_API_ADAPTER, "route", lambda _: {
        "ok": True, "provider": "osrm", "freshness": {"state": freshness},
        "data": {"routes": [{"distance": 719000, "duration": 71900,
                             "geometry": {"type": "LineString", "coordinates": coords}}]},
    })
    send, _ = journey_client
    result = send(f"Lập tour {ORIGIN['name']} → {DESTINATION['name']} 1 ngày")
    day = result["days"][0]
    assert result["route_provider_status"]["1"]["state"] == "ERROR"
    assert day["route_geometry_status"] == "ESTIMATE_ONLY" and day["route_geometry"] is None
    assert day["routing_source"] == "hdvia-haversine-estimate" and day["routing_confidence"] == "ESTIMATE"
    assert 170 < day["distance_km"] < 180 and 200 < day["estimated_drive_minutes"] < 280


def test_departure_proposal_preserves_original_and_requires_confirmation(journey_client):
    import app
    from uuid import uuid4

    raw = "  Khởi hành 11/06/2035\nNgày 1: Đà Nẵng - Hội An\n09:00: Tham quan Hội An\nNgày 2: Huế\n09:00: Tham quan Đại Nội Huế\n  "
    with closing(app.db()) as conn:
        uid = conn.execute("SELECT id FROM users WHERE email=?", ("journey-59@example.invalid",)).fetchone()["id"]
    client = app.app.test_client()
    with client.session_transaction() as session:
        session.update(uid=uid, session_version=1, journey_session_id="qa-departure")
    csrf = hmac.new(app.app.secret_key.encode(), f"hdvia-csrf:{uid}".encode(), sha256).hexdigest()

    def submit(message, *, context="", target=None, request_id=None):
        body = {"message": message, "context_token": context, "request_id": request_id or str(uuid4())}
        if target is not None:
            body["departure_confirmation"] = target
        return client.post("/api/v1/conversation", json=body, headers={"X-CSRF-Token": csrf})

    tour = submit(raw).get_json()
    assert tour["original_itinerary"] == raw
    assert tour["replace_workspace"] and tour["workspace"]["journey_id"]
    context = tour["context_token"]
    preview = submit("Nếu khởi hành 14/06/2035 thì sao?", context=context).get_json()
    assert preview["context_token"] == context and not preview["replace_workspace"]
    assert preview["departure_proposal"]["date"] == "2035-06-14"
    assert preview["answer"].startswith("Phương án nếu khởi hành ngày 14/06/2035.")
    assert preview["result"]["operations"]["days"][0]["time_budget"]["fixed_window_minutes"] is None
    assert "Chưa đủ mốc bắt đầu và kết thúc" in preview["answer"]
    assert "chiếm 0 phút" not in preview["answer"]
    with closing(app.db()) as conn:
        assert conn.execute("SELECT itinerary FROM journeys").fetchone()["itinerary"] == raw
        assert conn.execute("SELECT COUNT(*) FROM journeys").fetchone()[0] == 1
    token = preview["departure_proposal"]["token"]
    assert submit("Xác nhận khởi hành 2035-06-15", context=context, target=token).status_code == 409
    with closing(app.db()) as conn:
        conn.execute("CREATE TRIGGER qa_cannot_save_departure BEFORE INSERT ON journeys "
                     "BEGIN SELECT RAISE(ABORT, 'QA save failure'); END")
        conn.commit()
    failed = submit("Xác nhận khởi hành 2035-06-14", context=context, target=token)
    assert failed.status_code == 503 and not failed.get_json()["ok"]
    with closing(app.db()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM journeys").fetchone()[0] == 1
        conn.execute("DROP TRIGGER qa_cannot_save_departure")
        conn.commit()
    key = str(uuid4())
    confirmed = submit("Xác nhận khởi hành 2035-06-14", context=context, target=token, request_id=key).get_json()
    assert confirmed["replace_workspace"] and confirmed["original_itinerary"] == raw
    assert confirmed["result"]["operations"]["start_date"] == "2035-06-14"
    assert confirmed["answer"].startswith("Đã xác nhận khởi hành ngày 14/06/2035.")
    assert "Ngày 2 (15/06/2035)" in confirmed["answer"]
    replay = submit("Xác nhận khởi hành 2035-06-14", context=context, target=token, request_id=key).get_json()
    assert replay["original_itinerary"] == raw and replay["workspace"]["journey_id"] == confirmed["workspace"]["journey_id"]
    assert replay["answer"] == confirmed["answer"]
    with closing(app.db()) as conn:
        assert [row["itinerary"] for row in conn.execute("SELECT itinerary FROM journeys ORDER BY id").fetchall()] == [raw, raw]


def test_reopen_saved_journey_preserves_scope_without_showing_archived_weather(journey_client):
    import json
    import re
    from chat_context import read_context
    import app

    with closing(app.db()) as conn:
        uid = conn.execute("SELECT id FROM users WHERE email=?", ("journey-59@example.invalid",)).fetchone()["id"]
        itinerary = "  Ngày 1: Đà Nẵng → Hội An\n09:00: Tham quan.\n"
        snapshot = {"places": [{"name": "Đà Nẵng"}], "days": [{"day": 1, "places": ["Đà Nẵng"]}],
                    "weather": {"Đà Nẵng": [{"condition": "OLD_WEATHER"}]}}
        row = conn.execute("INSERT INTO journeys(user_id,title,itinerary,result_json,created_at) VALUES(?,?,?,?,?) RETURNING id",
                           (uid, "Tour QA đã lưu", itinerary, json.dumps(snapshot), app.now())).fetchone()
        conn.commit()
    saved = row["id"]
    client = app.app.test_client()
    with client.session_transaction() as session:
        session.update(uid=uid, session_version=1)
    assert f"/tro-ly-huong-dan-vien?saved={saved}" in client.get("/").text
    assert client.get(f"/tro-ly-huong-dan-vien?saved={saved}").status_code == 200
    response = client.get(f"/journey?view=narration&saved={saved}")
    assert response.status_code == 200 and response.cache_control.no_store
    assert f'<pre class="no-icon-replace">{itinerary}</pre>' in response.text
    assert "OLD_WEATHER" not in response.text
    state = json.loads(re.search(r'id="workspace-initial-data"[^>]*>(.+?)</script>', response.text, re.S).group(1))
    token = state["context_token"]
    assert read_context(app.app.secret_key, token, uid, 1)["journey_id"] == saved
    assert read_context(app.app.secret_key, token, uid + 1, 1) == {}
    assert client.get(f"/journey?saved={saved + 1}").status_code == 404


def test_reopen_supplied_tour_keeps_dates_and_identification_without_provider_observations(journey_client):
    import json
    import app

    itinerary = "Ngày 1: Đà Nẵng\nNgày 2: Hội An"
    stored = {
        "places": [{"name": "Đà Nẵng"}, {"name": "Hội An"}],
        "days": [{"day": 1, "places": ["Đà Nẵng"]}, {"day": 2, "places": ["Hội An"]}],
        "operations": {"kind": "SUPPLIED_TOUR", "days": [
            {"day": 1, "date": "2035-06-14"},
            {"day": 2, "date": "2035-06-15", "transfer_segments": [{"origin": "OLD_ROUTE_ORIGIN"}]},
        ]},
        "weather": {"Hội An": [{"condition": "OLD_WEATHER_OBSERVATION", "date": "2035-06-15"}]},
    }
    with closing(app.db()) as conn:
        uid = conn.execute("SELECT id FROM users WHERE email=?", ("journey-59@example.invalid",)).fetchone()["id"]
        row = conn.execute(
            "INSERT INTO journeys(user_id,title,itinerary,result_json,created_at) VALUES(?,?,?,?,?) RETURNING id",
            (uid, "Tour QA có ngày", itinerary, json.dumps(stored), app.now()),
        ).fetchone()
        conn.commit()
    client = app.app.test_client()
    with client.session_transaction() as session:
        session.update(uid=uid, session_version=1)
    response = client.get(f"/hanh-trinh?saved={row['id']}")
    assert response.status_code == 200 and response.cache_control.no_store
    assert f'<pre class="no-icon-replace">{itinerary}</pre>' in response.text
    assert "Điểm đã nhận diện (không phải tuyến)" in response.text
    assert "<small>2035-06-14</small>" in response.text
    assert "<small>2035-06-15</small>" in response.text
    assert "OLD_WEATHER_OBSERVATION" not in response.text
    assert "OLD_ROUTE_ORIGIN" not in response.text


def test_generated_journey_change_requires_confirmation(journey_client, monkeypatch):
    import json
    from uuid import uuid4

    import app
    from chat_context import issue_context

    from place_intelligence import OPEN_API_ADAPTER
    monkeypatch.setattr(OPEN_API_ADAPTER, "reverse_admin", lambda *_: {"ok": False})
    original = "Ngày 1: Đà Nẵng → Hội An\nNgày 2: Huế"
    snapshot = {"intent": "ITINERARY", "itinerary": original,
                "places": [{"name": name} for name in ("Đà Nẵng", "Hội An", "Huế")],
                "days": [{"day": 1, "places": ["Đà Nẵng", "Hội An"]}, {"day": 2, "places": ["Huế"]}]}
    with closing(app.db()) as conn:
        uid = conn.execute("SELECT id FROM users WHERE email=?", ("journey-59@example.invalid",)).fetchone()["id"]
        saved = conn.execute(
            "INSERT INTO journeys(user_id,title,itinerary,result_json,created_at) VALUES(?,?,?,?,?) RETURNING id",
            (uid, "Tour QA", original, json.dumps(snapshot), app.now()),
        ).fetchone()["id"]
        conn.commit()
    client = app.app.test_client()
    with client.session_transaction() as session:
        session.update(uid=uid, session_version=1, journey_session_id="qa-adjustment")
    csrf = hmac.new(app.app.secret_key.encode(), f"hdvia-csrf:{uid}".encode(), sha256).hexdigest()
    context = issue_context(app.app.secret_key, uid, 1, snapshot, saved)
    question = "Chuyển Hội An sang ngày 2"

    def submit(question, approval=None, request_id=None):
        return client.post("/api/v1/conversation", headers={"X-CSRF-Token": csrf}, json={
            "message": question, "context_token": context, "request_id": request_id or str(uuid4()),
            "change_confirmation": approval,
        })

    proposal = submit(question).get_json()
    assert not proposal["replace_workspace"] and proposal["context_token"] == context
    token = proposal["change_proposal"]["token"]
    with closing(app.db()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM journeys").fetchone()[0] == 1
    assert submit("Chuyển Hội An sang ngày 1", token).status_code == 409
    key = str(uuid4())
    confirmed = submit(question, token, key).get_json()
    assert confirmed["replace_workspace"] and confirmed["workspace"]["journey_id"] != saved
    assert submit(question, token, key).get_json()["workspace"]["journey_id"] == confirmed["workspace"]["journey_id"]
    with closing(app.db()) as conn:
        rows = conn.execute("SELECT itinerary FROM journeys ORDER BY id").fetchall()
        assert len(rows) == 2 and rows[0][0] == original and rows[1][0] != original
