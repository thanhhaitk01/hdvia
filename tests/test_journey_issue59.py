import hashlib
import hmac
import socket

import pytest


@pytest.fixture
def journey_client(monkeypatch, tmp_path):
    def no_network(*_args, **_kwargs):
        raise OSError("Outbound network disabled for Journey regression")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    import app as hd
    import knowledge_self_healing
    from journey_engine.engine import OPEN_API_ADAPTER

    monkeypatch.setattr(hd, "DB", str(tmp_path / "journey-59.db"))
    monkeypatch.setattr(knowledge_self_healing, "CACHE", tmp_path / "knowledge-reference-cache.json")
    monkeypatch.setattr(hd.engine, "weather_provider", lambda _place: [])
    monkeypatch.setattr(hd.engine, "geocoder", hd.engine._persistent_coordinate)
    monkeypatch.setattr(hd.engine, "_open_api_geocoder", hd.engine._persistent_coordinate)
    routes = []

    def route(coords):
        routes.append(coords)
        return {"ok": False, "provider": "osrm", "freshness": {"state": "ERROR"}}

    monkeypatch.setattr(OPEN_API_ADAPTER, "route", route)
    hd.init_db()
    db = hd.db()
    uid = db.execute(
        "INSERT INTO users(name,phone,email,password_hash,role,trust_level,status,created_at,session_version) VALUES(?,?,?,?,?,?,?,?,?)",
        ("QA", "", "journey-59@example.invalid", "", "USER", "L1", "ACTIVE", hd.now(), 1),
    ).lastrowid
    db.commit()
    db.close()
    secret = hd.app.secret_key.encode()
    token = hmac.new(secret, f"hdvia-csrf:{uid}".encode(), hashlib.sha256).hexdigest()
    with hd.app.test_client() as client:
        with client.session_transaction() as session:
            session.update(uid=uid, session_version=1)

        def send(message):
            routes.clear()
            response = client.post("/api/v1/conversation", json={"message": message}, headers={"X-CSRF-Token": token})
            assert response.status_code == 200, response.get_json()
            return response.get_json()["result"]

        yield send, routes


def test_one_day_program_review_does_not_geocode_the_whole_route(journey_client):
    send, routes = journey_client
    result = send("Phân tích lịch trình ngày 12/12/2026\nNgày 1: Đà Nẵng - Hội An")
    assert result["intent"] == "ITINERARY"
    assert result["start_date"] == "2026-12-12"
    assert result["operations"]["kind"] == "SUPPLIED_TOUR"
    assert [p["name"] for p in result["places"]] == ["Đà Nẵng", "Hội An"]
    assert result["route_provider_status"]["1"]["state"] == "NOT_REQUESTED"
    assert not routes


def test_saved_supplied_tour_keeps_unverified_routes_and_dates_out_of_summary():
    from app import app
    from flask import render_template
    from journey_workspace_view import workspace_view

    itinerary = "Ngày 1: Huế\nNgày 2: Hội An"
    result = {
        "title": "Hồ sơ tác nghiệp HDV",
        "itinerary": itinerary,
        "start_date": "2035-06-14",
        "places": [{"name": "Huế"}, {"name": "Hội An"}],
        "days": [{"day": 1, "places": ["Huế"]}, {"day": 2, "places": ["Hội An"]}],
        "operations": {"kind": "SUPPLIED_TOUR", "days": [
            {"day": 1, "date": "2035-06-14"}, {"day": 2, "date": "2035-06-15"},
        ]},
        "weather": {"Hội An": [
            {"date": "2035-06-14", "condition": "Dự báo lệch ngày QA"},
            {"date": "2035-06-15", "condition": "Dự báo đúng ngày QA"},
        ]},
        "risk_map": {"Hội An": {"level": "LOW", "reason": "Cảnh báo cấp điểm QA"}},
        "briefing": [{"day": 2, "talking_points": ["Thuyết minh tự đề xuất QA"]}],
    }
    with app.test_request_context("/hanh-trinh"):
        html = render_template(
            "journey.html", result=result, original_itinerary=itinerary,
            workspace_data=workspace_view(result, 1),
        )
    original, summary = html.split('id="workspace-itinerary-content"', 1)
    summary = summary.split('id="journey-knowledge"', 1)[0]
    assert itinerary in original
    assert "Điểm đã nhận diện (không phải tuyến)" in summary
    assert "<b>Huế · Hội An</b>" in summary
    assert "<small>2035-06-14</small>" in summary
    assert "<small>2035-06-15</small>" in summary
    assert "Dự báo đúng ngày QA" in summary
    assert "Dự báo lệch ngày QA" not in summary
    assert "Cảnh báo cấp điểm QA" not in summary
    assert "Thuyết minh tự đề xuất QA" not in summary


@pytest.mark.parametrize(("query", "stops", "day_count"), [
    ("Hà Nội - Ninh Bình - Vinh - Huế - Đà Nẵng - Quy Nhơn - Nha Trang 7 ngày",
     ["Hà Nội", "Ninh Bình", "Vinh", "Huế", "Đà Nẵng", "Quy Nhơn", "Nha Trang"], 7),
    ("Bản Giốc - Hà Nội 2 ngày", ["Bản Giốc", "Hà Nội"], 2),
    ("Buôn Ma Thuột - Pleiku - Đà Lạt 2 ngày", ["Buôn Ma Thuột", "Pleiku", "Đà Lạt"], 2),
    ("Cần Thơ - Mỹ Tho - Châu Đốc 1 ngày", ["Cần Thơ", "Mỹ Tho", "Châu Đốc"], 1),
    ("Hà Nội - Điểm QA Chưa Rõ - Huế 2N1Đ", ["Hà Nội", "Điểm QA Chưa Rõ", "Huế"], 2),
])
def test_compact_itinerary_preserves_explicit_route_and_duration(journey_client, query, stops, day_count):
    send, _ = journey_client
    result = send(query)
    days = result["days"]
    assert result["itinerary"] == query
    assert len(days) == day_count
    assert [name for day in days for name in day["places"]] == stops
    assert [stop["input_label"] for stop in result["route_stops"]] == stops
    assert [stop["position"] for stop in result["route_stops"]] == sorted(stop["position"] for stop in result["route_stops"])
    assert all(day["day_assignment"] == "PROPOSAL" for day in days)
    for candidate in result["tour_intelligence"]["candidates"]:
        assert [row["anchors"] for row in candidate["daily_plan"]] == [day["places"] for day in days]
    if "Điểm QA Chưa Rõ" in stops:
        unresolved = result["route_stops"][1]
        assert unresolved["resolution_status"] == "UNRESOLVED"
        assert unresolved["lat"] is None and unresolved["lon"] is None
        assert days[0]["distance_km"] is None


def test_inline_day_brief_and_more_days_than_stops(journey_client):
    send, _ = journey_client
    query = "Lập hành trình 3 ngày: Ngày 1 Huế; Ngày 2 Đà Nẵng; Ngày 3 Hội An"
    result = send(query)
    assert result["itinerary"] == query
    assert [day["places"] for day in result["days"]] == [["Huế"], ["Đà Nẵng"], ["Hội An"]]
    assert [day["places"] for day in send("Lập tour Huế 3 ngày")["days"]] == [["Huế"], ["Huế"], ["Huế"]]
    days = send("Huế - Đà Nẵng 4 ngày")["days"]
    assert [day["places"] for day in days] == [["Huế"], [], [], ["Đà Nẵng"]]


def test_request_beyond_limit_keeps_source_and_consistent_proposals(journey_client):
    send, _ = journey_client
    query = "Huế - Đà Nẵng 15 ngày"
    result = send(query)
    assert result["itinerary"] == query
    assert result["requested_days"] == 15 and result["day_limit"] == 14
    assert len(result["days"]) == 14
    assert any(flag["code"] == "TOO_MANY_DAYS" for flag in result["quality"]["flags"])
    assert all(row["days"] == len(row["daily_plan"]) == 14 for row in result["tour_intelligence"]["candidates"])


def test_tour_range_crosses_year_without_promoting_event_date(journey_client):
    send, _ = journey_client
    cross_year = "30/12 - 02/01/2027\nNgày 1: Huế\n08:00: Tham quan.\nNgày 2: Đà Nẵng\n09:00: Tham quan."
    result = send(cross_year)
    assert result["itinerary"] == cross_year and result["start_date"] == "2026-12-30"
    assert result["operations"]["days"][1]["date"] == "2026-12-31"
    event_date = "Ngày 1: Huế\n08:00: Tham quan.\nNgày 2: Đà Nẵng\n09:00: Khởi hành ngày 22/12/2027 đi Hội An."
    result = send(event_date)
    assert result["start_date"] is None
    event = result["operations"]["days"][1]["events"][0]
    assert "22/12/2027" in event["text"] and event["source_dates"] == ["22/12/2027"] and event["start"] == "09:00"


def test_yearless_date_headings_keep_printed_dates_without_forecast_mapping(journey_client):
    send, _ = journey_client
    raw = "22/12\n08:00: Tham quan Huế.\n23/12\n09:00: Tham quan Đà Nẵng."
    result = send(raw)
    assert result["itinerary"] == raw and result["start_date"] is None
    assert [day["source_date"] for day in result["operations"]["days"]] == ["22/12", "23/12"]
    assert [day["date"] for day in result["operations"]["days"]] == [None, None]
    assert all(day["forecast_dates"] == [] for day in result["weather_impact"])


@pytest.mark.parametrize(("activity", "mode"), [
    ("Bay từ Hà Nội đến Phú Quốc", "AIR"),
    ("Đi tàu hỏa từ Huế đến Đà Nẵng", "RAIL"),
])
def test_b05_nonroad_activity_never_requests_or_estimates_a_road_route(journey_client, activity, mode):
    send, routes = journey_client
    result = send("Lập hành trình 1 ngày: Ngày 1: " + activity)
    day = result["days"][0]
    assert day["estimated_drive_minutes"] is None
    assert day["distance_km"] is None
    assert not routes
    leg = result["operations"]["days"][0]["transfer_segments"][0]
    assert leg["modes"] == [mode] and leg["origin"] and leg["destination"]
    assert leg["status"] == "MODE_OR_SERVICE_CONFIRM"


@pytest.mark.parametrize("overrides", [
    {"route_ready": False},
    {"resolution_status": "AMBIGUOUS"},
    {"resolution_status": "UNRESOLVED"},
    {"resolution_status": "COORDINATES_REQUIRED"},
    {"lat": float("nan")},
    {"lat": True},
    {"lon": 181.0},
])
def test_b05_day_feasibility_rejects_held_coordinates(monkeypatch, overrides):
    """A held/invalid endpoint must not enter even an estimated road duration."""
    import importlib
    module = importlib.import_module("journey_engine.engine")
    engine = module.JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: None)
    calls = []

    def distance(a, b):
        calls.append((a, b))
        return 100.0

    monkeypatch.setattr(module, "haversine_km", distance)
    a = {"name": "Huế", "lat": 16.46, "lon": 107.59, "route_ready": True}
    b = {"name": "Đà Nẵng", "lat": 16.05, "lon": 108.20, "route_ready": True, **overrides}
    days = [{"day": 1, "text": "Huế - Đà Nẵng", "places": [a, b],
             "transport_modes": ["ROAD"], "time_windows": [], "activities": []}]
    engine._validate_time_feasibility(days)
    assert not calls, "Unverified or invalid endpoint entered day-level distance estimation"


def test_b05_day_feasibility_preserves_valid_road_estimate(monkeypatch):
    import importlib
    module = importlib.import_module("journey_engine.engine")
    engine = module.JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: None)
    calls = []

    def distance(a, b):
        calls.append((a, b))
        return 100.0

    monkeypatch.setattr(module, "haversine_km", distance)
    a = {"name": "Huế", "lat": 16.46, "lon": 107.59, "route_ready": True}
    b = {"name": "Đà Nẵng", "lat": 16.05, "lon": 108.20, "route_ready": True}
    days = [{"day": 1, "text": "Huế - Đà Nẵng", "places": [a, b],
             "transport_modes": ["ROAD"], "time_windows": [], "activities": []}]
    engine._validate_time_feasibility(days)
    assert len(calls) == 1


def test_b05_api_held_endpoint_never_calls_road_provider(journey_client, monkeypatch):
    import app as hd
    send, routes = journey_client
    original = hd.engine.parse_days

    def held_days(raw):
        days = original(raw)
        for day in days:
            for p in [*day.get("places", []), *day.get("stops", [])]:
                if p["name"] == "Đà Nẵng":
                    p.update(lat=16.05, lon=108.20, route_ready=False)
        return days

    monkeypatch.setattr(hd.engine, "parse_days", held_days)
    result = send("Huế - Đà Nẵng 1 ngày")
    day = result["days"][0]
    assert day["places"] == ["Huế", "Đà Nẵng"]
    assert not routes
    assert day["distance_km"] is None
    assert day["estimated_drive_minutes"] is None
    assert day["route_geometry"] is None


@pytest.mark.parametrize(("geometry", "valid"), [
    (None, False),
    ({"type": "LineString", "coordinates": [[107.59, 16.46], [107.59, 16.46]]}, False),
    ({"type": "LineString", "coordinates": [[107.59, 16.46], [181, 16.05]]}, False),
    ({"type": "LineString", "coordinates": [[107.59, 16.46], [108.20, 16.05]]}, True),
])
def test_b05_api_day_geometry_guard(journey_client, monkeypatch, geometry, valid):
    from journey_engine.engine import OPEN_API_ADAPTER
    send, routes = journey_client

    def route(coords):
        routes.append(coords)
        return {"ok": True, "provider": "osrm", "freshness": {"state": "LIVE"},
                "data": {"routes": [{"distance": 100000, "duration": 7200, "geometry": geometry}]}}

    monkeypatch.setattr(OPEN_API_ADAPTER, "route", route)
    day = send("Huế - Đà Nẵng 1 ngày")["days"][0]
    assert routes
    assert day["distance_km"] == 100.0
    assert day["route_geometry"] == (geometry if valid else None)
    assert day["route_geometry_status"] == ("LIVE_OSRM_GEOJSON" if valid else "GEOMETRY_UNAVAILABLE")


@pytest.mark.parametrize(("activity", "mode", "origin", "destination"), [
    ("Đi tàu cao tốc Rạch Giá – Phú Quốc", "SEA", "Rạch Giá", "Phú Quốc"),
    ("Đi thuyền Cần Thơ – Mỹ Tho", "INLAND_WATER", "Cần Thơ", "Mỹ Tho"),
    ("Đi tàu hỏa Huế – Đà Nẵng", "RAIL", "Huế", "Đà Nẵng"),
    ("Bay từ Hà Nội – Phú Quốc", "AIR", "Hà Nội", "Phú Quốc"),
])
def test_b05_explicit_nonroad_leg_does_not_invent_service(activity, mode, origin, destination):
    from journey_operations import transfer_segments
    places = [{"name": origin, "lat": 16.0, "lon": 108.0, "route_ready": True},
              {"name": destination, "lat": 17.0, "lon": 108.0, "route_ready": True}]
    calls = []
    rows = [{"text": activity, "start": "08:00", "end": "10:00", "part": None,
             "choice": False, "extra": False}]
    legs = transfer_segments(rows, places, route_provider=lambda coords: calls.append(coords))
    assert len(legs) == 1
    leg = legs[0]
    assert leg["modes"] == [mode]
    assert (leg["origin"], leg["destination"]) == (origin, destination)
    assert leg["status"] == "MODE_OR_SERVICE_CONFIRM"
    assert leg["distance_km"] is None and leg["duration_minutes"] is None
    assert not calls


def test_b05_mixed_mode_routes_only_road_and_preserves_shared_window():
    from journey_operations import transfer_segments, transfer_continuity, transfer_time_review
    rows = [{"text": "Đi xe Huế – Đà Nẵng, sau đó đi tàu hỏa Đà Nẵng – Quảng Ngãi",
             "start": "08:00", "end": "15:00", "part": None, "choice": False, "extra": False}]
    places = [{"name": name, "lat": lat, "lon": lon, "route_ready": True}
              for name, lat, lon in [("Huế", 16.46, 107.59), ("Đà Nẵng", 16.05, 108.20),
                                    ("Quảng Ngãi", 15.12, 108.80)]]
    calls = []

    def route(coords):
        calls.append(coords)
        return {"ok": True, "provider": "osrm", "freshness": {"state": "LIVE"},
                "data": {"routes": [{"distance": 100000, "duration": 7200}]}}

    legs = transfer_segments(rows, places, route_provider=route)
    assert [leg["modes"] for leg in legs] == [["ROAD"], ["RAIL"]]
    assert len(calls) == 1
    assert legs[0]["status"] == "ROAD_ESTIMATE_AVAILABLE"
    assert legs[1]["status"] == "MODE_OR_SERVICE_CONFIRM"
    assert legs[1]["duration_minutes"] is None
    assert all(leg["time_scope"] == "SHARED_EVENT_WINDOW" for leg in legs)
    assert transfer_continuity(legs)[0]["status"] == "ENDPOINT_LABEL_MATCH"
    timing = transfer_time_review(legs)[0]
    assert timing["status"] == "SHARED_OR_UNCLEAR_WINDOW"
    assert timing["feasibility"] == "UNCONFIRMED"
    assert timing["check_in_deadline"] is None


def test_b05_shared_port_review_retains_multiple_functions_and_hold():
    from journey_engine.transport_site_review import inventory_from_candidates, learning_batch

    report = inventory_from_candidates([
        {"candidate_id": "qa:mixed", "canonical_name_candidate": "Cảng cá Mẫu"},
        {"candidate_id": "qa:passenger", "canonical_name_candidate": "Cảng tàu khách Mẫu"},
        {"candidate_id": "qa:bus", "canonical_name_candidate": "Bến xe Mẫu"},
    ])
    assert report["site_count"] == 3 and report["task_count"] == 18
    sites = {s["candidate_id"]: s for s in report["sites"]}
    assert sites["qa:mixed"]["facility_type_hint"] == "WATER_TERMINAL"
    assert all(not s["route_ready"] and s["entity_id"] is None for s in sites.values())
    tasks = {(t["candidate_id"], t["field"]): t for t in report["tasks"]}
    for cid in ("qa:mixed", "qa:passenger"):
        assert any("đa chức năng" in e for e in tasks[cid, "IDENTITY"]["required_evidence"])
        assert any("cảng cá" in e and "chở khách" in e for e in tasks[cid, "SERVICE"]["required_evidence"])
        assert any("phòng vé" in e for e in tasks[cid, "COORDINATES"]["required_evidence"])
        assert any("hiệu lực" in e for e in tasks[cid, "TRANSFER_RULES"]["required_evidence"])
    assert not any("đa chức năng" in e for e in tasks["qa:bus", "IDENTITY"]["required_evidence"])
    batch = learning_batch(report, limit=18)
    assert batch["count"] == 18
    assert all(r["publication_policy"] == "REVIEW_REQUIRED" and
               r["curator_approved_for_publication"] is False for r in batch["records"])
    by_key = {(r["site_key"], r["research_field"]): r for r in batch["records"]}
    assert by_key["qa:mixed", "SERVICE"]["required_evidence"] == tasks["qa:mixed", "SERVICE"]["required_evidence"]
    assert all("lat" not in r and "lon" not in r for r in batch["records"])


def test_b05_shared_port_review_rejects_removed_passenger_evidence():
    from journey_engine.transport_site_review import inventory_from_candidates, learning_batch

    report = inventory_from_candidates([{"candidate_id": "qa:mixed",
                                         "canonical_name_candidate": "Cảng cá Mẫu"}])
    service = next(t for t in report["tasks"] if t["field"] == "SERVICE")
    service["required_evidence"] = [e for e in service["required_evidence"] if "chở khách" not in e]
    with pytest.raises(ValueError):
        learning_batch(report)


def test_b05_staged_evidence_inventory_links_exact_ids_without_publication(synthetic_transport_inventory):
    from journey_engine.transport_site_review import registry_transport_inventory

    report = registry_transport_inventory()
    summary = report["staged_evidence_summary"]
    assert summary["linked_observations"] == 79
    assert summary["unlinked_inventory_sites"] == 1
    assert summary["policy"] == "REVIEW_ONLY_NOT_VERIFIED"
    assert {m: x["observations"] for m, x in summary["by_mode"].items()} == {
        "air": 24, "rail": 38, "water": 9, "bus": 8,
    }
    assert all(s["route_ready"] is False and s["lat"] is None and s["lon"] is None
               for s in report["sites"])
    for site in report["sites"]:
        if site["candidate_id"].startswith("transport-lead:"):
            observation = site["staged_evidence_ref"]
            assert observation["candidate_id"] == site["candidate_id"]
            assert observation["review_status"] == "REVIEW_REQUIRED"


@pytest.mark.parametrize("tamper", ["duplicate", "missing", "published", "coordinate", "wrong_mode"])
def test_b05_staged_evidence_rejects_invalid_observations(tamper, synthetic_transport_inventory):
    import json
    from journey_engine.transport_site_review import (
        ROOT, STAGED_EVIDENCE_FILES, link_staged_evidence, registry_transport_inventory,
    )

    report = registry_transport_inventory()
    payloads = {m: json.loads((ROOT / p).read_text(encoding="utf-8"))
                for m, p in STAGED_EVIDENCE_FILES.items()}
    rows = payloads["air"]["records"]
    if tamper == "duplicate":
        rows.append(dict(rows[0]))
    elif tamper == "missing":
        rows.pop()
    elif tamper == "published":
        rows[0]["publication_status"] = "PUBLISHED"
    elif tamper == "coordinate":
        rows[0]["lat"] = 16.0
    elif tamper == "wrong_mode":
        rows[0]["candidate_id"] = payloads["rail"]["records"][0]["candidate_id"]
    with pytest.raises(ValueError):
        link_staged_evidence(report, payloads)


def test_b05_coordinates_link_all_rail_records_to_research_without_route_approval(synthetic_transport_inventory):
    import json
    from journey_engine.transport_site_review import (
        ROOT, STAGED_EVIDENCE_FILES, learning_batch, registry_transport_inventory,
    )

    report = registry_transport_inventory()
    rows = json.loads((ROOT / STAGED_EVIDENCE_FILES["rail"]).read_text())["records"]
    expected = {row["candidate_id"]: row for row in rows}
    tasks = {}
    offset = 0
    while offset is not None:
        batch = learning_batch(report, offset=offset)
        tasks.update({row["site_key"]: row for row in batch["records"]
                      if row["research_field"] == "COORDINATES" and row["site_key"] in expected})
        offset = batch["next_offset"]
    assert len(tasks) == len(expected) == 38
    assert sum(len(row["coordinate_observations"]) for row in rows) == 40
    for key, task in tasks.items():
        review = task["staged_evidence_ref"]["coordinate_review"]
        assert review["coordinate_observations"] == expected[key]["coordinate_observations"]
        assert review["observation_indexes_by_scope"]["PASSENGER_ENTRANCE"] == []
        assert review["observation_indexes_by_scope"]["GROUP_PICKUP"] == []
        assert review["datum_verification"] == review["current_admin_scope_verification"] == "UNVERIFIED"
        assert review["verification_status"] == "REVIEW_REQUIRED"
        assert task["entity_id"] is None and task["curator_approved_for_publication"] is False
    hanoi = tasks["transport-lead:rail:qa-mixed"]["staged_evidence_ref"]["coordinate_review"]
    assert hanoi["observation_indexes_by_scope"]["UNSPECIFIED_DIRECTIONS_TARGET"] == [0]
    assert hanoi["observation_indexes_by_scope"]["FACILITY"] == [1, 2]
    ninh_binh = tasks["transport-lead:rail:qa-historic"]["staged_evidence_ref"]["coordinate_review"]
    assert ninh_binh["coordinate_observations"][0]["coordinate_datum"] == "NOT_VERIFIED_FOR_WGS84_ROUTING"
    assert ninh_binh["coordinate_observations"][0]["historical_administrative_label"]


@pytest.mark.parametrize(("key", "value"), [
    ("source_url", "https://"),
    ("target_url", "https://user@example.test/"),
    ("observed_on", "2026-02-30"),
    ("latitude", float("nan")),
    ("longitude", 181),
    ("scope", "ROUTABLE"),
    ("coordinate_datum", "WGS84"),
    ("historical_administrative_label", ""),
    ("route_ready", True),
])
def test_b05_invalid_rail_coordinate_observations_cannot_enter_learning(key, value, synthetic_transport_inventory):
    from journey_engine.transport_site_review import learning_batch, registry_transport_inventory

    report = registry_transport_inventory()
    site = next(row for row in report["sites"] if row["candidate_id"] == "transport-lead:rail:qa-historic")
    site["staged_evidence_ref"]["coordinate_review"]["coordinate_observations"][0][key] = value
    with pytest.raises(ValueError, match="rail coordinate"):
        learning_batch(report)


def test_b05_rail_gate_and_group_pickup_remain_separate_review_observations(synthetic_transport_inventory):
    import json
    from journey_engine.transport_site_review import (
        ROOT, STAGED_EVIDENCE_FILES, link_staged_evidence, registry_transport_inventory,
    )

    payloads = {mode: json.loads((ROOT / path).read_text(encoding="utf-8"))
                for mode, path in STAGED_EVIDENCE_FILES.items()}
    row = payloads["rail"]["records"][0]
    for scope in ("PASSENGER_ENTRANCE_REFERENCE", "GROUP_PICKUP_POINT_REFERENCE"):
        row["coordinate_observations"].append({
            "scope": scope, "latitude": 21.024, "longitude": 105.841,
            "source_url": "https://example.test/station-map", "locator": scope,
            "observed_on": "2026-12-10",
        })
    report = link_staged_evidence(registry_transport_inventory(), payloads)
    site = next(item for item in report["sites"] if item["candidate_id"] == row["candidate_id"])
    review = site["staged_evidence_ref"]["coordinate_review"]
    assert review["observation_indexes_by_scope"]["PASSENGER_ENTRANCE"] == [3]
    assert review["observation_indexes_by_scope"]["GROUP_PICKUP"] == [4]
    assert review["verification_status"] == "REVIEW_REQUIRED"
    assert site["route_ready"] is False and site["lat"] is None and site["lon"] is None


def test_b05_staged_transport_inventory_keeps_the_full_learning_queue(synthetic_transport_inventory):
    from journey_engine.transport_site_review import learning_batch, registry_transport_inventory

    report = registry_transport_inventory()
    assert report["staged_evidence_summary"]["linked_observations"] == 79
    tasks = [task for offset in range(0, report["task_count"], 100)
             for task in learning_batch(report, offset=offset)["records"]]
    assert len(tasks) == len({task["candidate_id"] for task in tasks}) == 480
    assert all(site["route_ready"] is False and site["lat"] is None and site["lon"] is None
               for site in report["sites"])
    assert all(task["publication_policy"] == "REVIEW_REQUIRED"
               and task["curator_approved_for_publication"] is False
               and task["entity_id"] is None for task in tasks)


def test_b05_unobserved_transport_coordinates_keep_the_full_learning_queue():
    from journey_engine.transport_site_review import (
        STAGED_EVIDENCE_FILES, inventory_from_candidates, learning_batch, link_staged_evidence,
    )

    payloads = {mode: {"policy": "REVIEW_REQUIRED_NO_ROUTING_OR_PUBLICATION", "records": []}
                for mode in STAGED_EVIDENCE_FILES}
    candidates = []
    for mode, name, coordinates in (
        ("air", "Sân bay Kiểm Thử", {}),
        ("water", "Cảng cá Kiểm Thử", {"coordinate_observations": None}),
        ("bus", "Bến xe Kiểm Thử", {"coordinate_observations": []}),
    ):
        key = f"transport-lead:{mode}:fixture"
        candidates.append({"candidate_id": key, "canonical_name_candidate": name})
        payloads[mode]["records"].append({
            "candidate_id": key, "identity_source": {"url": "https://example.test/fixture", "locator": name},
            "observed_on": "2026-12-10", "review_status": "REVIEW_REQUIRED",
            "publication_status": "NOT_PUBLISHED", "route_ready": False,
            "service_status": "UNCONFIRMED", **coordinates,
        })
    report = link_staged_evidence(inventory_from_candidates(candidates), payloads)
    tasks = learning_batch(report)["records"]
    assert len(tasks) == 18
    missing = [task for task in tasks if task["research_field"] == "COORDINATES"]
    assert {task["site_key"] for task in missing} == {row["candidate_id"] for row in candidates}
    for task in missing:
        review = task["staged_evidence_ref"]["coordinate_review"]
        assert review["coordinate_observations"] == []
        assert review["source_review_status"] is None
        assert review["verification_status"] == "REVIEW_REQUIRED"
        assert task["curator_approved_for_publication"] is False


@pytest.mark.parametrize(("mode", "scope", "bucket"), [
    ("air", "AERODROME_REFERENCE_POINT", "FACILITY"),
    ("air", "PASSENGER_TERMINAL_REFERENCE", "PASSENGER_TERMINAL"),
    ("water", "BERTH_REFERENCE", "BERTH"),
    ("water", "TICKET_OFFICE_REFERENCE", "TICKET_OFFICE"),
    ("bus", "PASSENGER_ENTRANCE_REFERENCE", "PASSENGER_ENTRANCE"),
    ("bus", "GROUP_PICKUP_POINT_REFERENCE", "GROUP_PICKUP"),
])
def test_b05_nonrail_coordinate_scope_and_malformed_source(mode, scope, bucket, synthetic_transport_inventory):
    import json
    from journey_engine.transport_site_review import (
        ROOT, STAGED_EVIDENCE_FILES, learning_batch, link_staged_evidence, registry_transport_inventory,
    )

    report = registry_transport_inventory()
    payloads = {key: json.loads((ROOT / path).read_text(encoding="utf-8"))
                for key, path in STAGED_EVIDENCE_FILES.items()}
    row = payloads[mode]["records"][0]
    row["coordinate_observations"] = None
    missing = link_staged_evidence(report, payloads)
    site = next(site for site in missing["sites"] if site["candidate_id"] == row["candidate_id"])
    assert site["staged_evidence_ref"]["coordinate_review"]["coordinate_observations"] == []
    observation = {"scope": scope, "latitude": 16.0, "longitude": 108.0,
                   "source_url": "https://example.test/fixture", "locator": "Synthetic reference",
                   "observed_on": "2026-12-10"}
    row.update(coordinate_observations=[observation], coordinate_review_status="REVIEW_REQUIRED",
               coordinate_review_note="Synthetic evidence for regression testing")
    linked = link_staged_evidence(report, payloads)
    key = row["candidate_id"]
    offset = next(i for i, task in enumerate(linked["tasks"]) if task["task_key"] == f"{key}:COORDINATES")
    task = learning_batch(linked, offset=offset, limit=1)["records"][0]
    review = task["staged_evidence_ref"]["coordinate_review"]
    assert review["coordinate_observations"] == [observation]
    assert {name: indexes for name, indexes in review["observation_indexes_by_scope"].items() if indexes} == {bucket: [0]}
    assert review["datum_verification"] == review["current_admin_scope_verification"] == "UNVERIFIED"
    assert task["curator_approved_for_publication"] is False
    site = next(site for site in linked["sites"] if site["candidate_id"] == key)
    assert site["route_ready"] is False and site["lat"] is None and site["lon"] is None

    observation["source_url"] = "https://"
    with pytest.raises(ValueError, match="transport coordinate"):
        link_staged_evidence(report, payloads)


def test_b05_fishing_port_stays_eligible_for_passenger_service_research():
    from journey_engine.transport_site_review import inventory_from_candidates, learning_batch

    report = inventory_from_candidates([{"candidate_id": "qa:fishing-port",
                                        "canonical_name_candidate": "Cảng cá Kiểm Thử"}])
    tasks = {row["research_field"]: row for row in learning_batch(report)["records"]}
    assert len(tasks) == 6
    assert any("khả năng chở khách" in requirement for requirement in tasks["SERVICE"]["required_evidence"])
    assert any("cầu bến" in requirement for requirement in tasks["COORDINATES"]["required_evidence"])
    assert all(task["curator_approved_for_publication"] is False for task in tasks.values())
