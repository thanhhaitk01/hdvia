"""Independent offline release contracts for Issue #59."""
import json
from concurrent.futures import ProcessPoolExecutor

import pytest

from knowledge_promotion_engine import KnowledgePromotionEngine
from test_conversation_issue59 import chat
from test_journey_issue59 import journey_client


# Ten corridors, five program formats per corridor. Synthetic future programs
# assert input fidelity and provider status, not the existence of a service.
CORRIDORS = (
    ("Hà Nội", "Sa Pa", "Hạ Long"),
    ("Hải Phòng", "Hạ Long", "Ninh Bình"),
    ("Bản Giốc", "Hà Nội", "Sa Pa"),
    ("Ninh Bình", "Vinh", "Huế"),
    ("Vinh", "Huế", "Đà Nẵng"),
    ("Đà Nẵng", "Hội An", "Quy Nhơn"),
    ("Buôn Ma Thuột", "Pleiku", "Đà Lạt"),
    ("Quy Nhơn", "Nha Trang", "Đà Lạt"),
    ("Cần Thơ", "Mỹ Tho", "Châu Đốc"),
    ("Đà Lạt", "Phú Quốc", "Cần Thơ"),
)


@pytest.mark.parametrize("stops", CORRIDORS)
@pytest.mark.parametrize("program", ["compact", "dated", "supplied", "multimodal", "unresolved"])
def test_program_keeps_scope_and_reports_missing_evidence(journey_client, stops, program):
    send, _ = journey_client
    first, middle, last = stops
    expected = [[first], [middle], [last]]
    if program == "compact":
        itinerary = " → ".join(stops) + " 3 ngày"
    elif program == "dated":
        itinerary = "\n".join(f"{20+i}/12/2027: {place}\n08:30: Tham quan." for i, place in enumerate(stops))
    elif program == "supplied":
        itinerary = "\n".join(f"Ngày {i}: {place}\n10:15: Ăn trưa theo chương trình." for i, place in enumerate(stops, 1))
    elif program == "multimodal":
        itinerary = f"Ngày 1: Bay từ {first} đến {middle}\n08:00: Tập trung.\nNgày 2: Đi tàu hỏa từ {middle} đến {last}\n09:30: Tham quan."
        expected = [[first, middle], [middle, last]]
    else:
        middle = "Điểm Hẹn Điều Hành Chưa Định Danh"
        itinerary = f"{first} → {middle} → {last} 3 ngày"
        expected[1] = [middle]

    result = send(itinerary)
    assert result["itinerary"] == itinerary
    assert [day["day"] for day in result["days"]] == list(range(1, len(expected) + 1))
    assert [day["places"] for day in result["days"]] == expected
    if program in {"dated", "supplied", "multimodal"}:
        assert result["operations"]["kind"] == "SUPPLIED_TOUR"
        assert len(result["operations"]["days"]) == len(expected)
    if program == "multimodal":
        assert all(day["distance_km"] is None for day in result["days"])
        assert all(day["estimated_drive_minutes"] is None for day in result["days"])
        assert [day["transfer_segments"][0]["modes"] for day in result["operations"]["days"]] == [["AIR"], ["RAIL"]]
    if program == "unresolved":
        unverified = next(stop for stop in result["route_stops"] if stop["name"] == middle)
        assert unverified["resolution_status"] == "UNRESOLVED"
        assert unverified["lat"] is None and unverified["lon"] is None
        assert result["days"][1]["distance_km"] is None
    if program == "dated":
        assert [day["date"] for day in result["operations"]["days"]] == ["2027-12-20", "2027-12-21", "2027-12-22"]
        assert all(not day["forecast_dates"] for day in result["weather_impact"])
    assert all(day.get("estimated_drive_minutes") is None or day["estimated_drive_minutes"] >= 0
               for day in result["days"])


@pytest.mark.parametrize("stops", CORRIDORS[::3])
def test_next_day_weather_and_plan_b_use_the_supplied_program(chat, stops):
    _, user = chat
    _, post = user("audit-tour")
    original = "\n".join(f"Ngày {i}: {place}\n09:45: Tham quan." for i, place in enumerate(stops, 1))
    first = post(original)
    follow = post(f"Ngày 2 tại {stops[1]} nếu mưa thì có phương án dự phòng gì?", first["context_token"])
    assert follow["workspace"]["journey_id"] == first["workspace"]["journey_id"]
    assert follow["result"]["itinerary"] == original
    assert follow["result"]["intent"] == "PLAN_B"
    assert "giả định" in follow["answer"].casefold()
    assert follow["result"]["data_status"] != "LIVE"


def _promote(root):
    task = {"entity_id": "synthetic:one", "entity": "Synthetic Site", "question": "What is documented?",
            "topic_id": "topic:09", "domain": "HISTORY"}
    evidence = {"status": "VERIFIED", "selected": {"value": "Synthetic evidence for isolated QA."},
                "evidence": [{"source": "Synthetic document", "url": "https://example.invalid/document", "locator": "p. 1"}]}
    return KnowledgePromotionEngine(root).promote(task, evidence)


def test_separate_processes_refuse_torn_tail_and_share_one_repaired_revision(tmp_path):
    ledger = KnowledgePromotionEngine(tmp_path).path
    ledger.parent.mkdir(parents=True)
    ledger.write_bytes(b'{"partial": "\xff')
    assert _promote(tmp_path) == {"promoted": False, "reason": "LEDGER_UNAVAILABLE"}
    assert ledger.read_bytes() == b'{"partial": "\xff'
    ledger.write_bytes(b"")
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_promote, [tmp_path] * 8))
    assert sum(row["promoted"] for row in results) == 1
    accepted = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert len(accepted) == 1 and accepted[0]["revision"] == 1
    assert _promote(tmp_path)["reason"] == "ALREADY_CURRENT"


def test_serverless_does_not_acknowledge_ephemeral_knowledge_write(monkeypatch, tmp_path):
    monkeypatch.setenv("VERCEL", "1")
    assert _promote(tmp_path) == {"promoted": False, "reason": "SERVERLESS_LEDGER_UNAVAILABLE"}
    assert not KnowledgePromotionEngine(tmp_path).path.exists()


def test_connectivity_latency_is_measured_during_each_provider_call(monkeypatch):
    import time
    import api_adapters

    def fast(*args):
        return {"ok": True}

    def slow(*args):
        time.sleep(.035)
        return {"ok": True}

    for name in ("open_meteo_geocode", "osrm_route", "open_meteo_air_quality", "open_meteo_marine",
                 "osm_search_place", "wikipedia_search", "wikidata_search", "sun_times", "wikimedia_image_search"):
        monkeypatch.setattr(api_adapters, name, fast)
    monkeypatch.setattr(api_adapters, "open_meteo_weather", slow)
    monkeypatch.setenv("HDVIA_ENABLE_LIVE_ROUTING", "true")
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", "https://reviewed-router.example.invalid")
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_PROFILES", "driving")
    adapter = api_adapters.OpenAPIAdapter()
    results = adapter.probe_connectivity()
    assert results["ok"]
    assert results["checks"]["weather"]["response_ms"] >= 30
    monkeypatch.delenv("HDVIA_OSRM_REVIEWED_BASE_URL")
    monkeypatch.setattr(api_adapters, "osrm_route", lambda *_: pytest.fail("unapproved probe called router"))
    assert adapter.probe_connectivity()["checks"]["routing"]["status"] == "DISABLED"


@pytest.mark.parametrize("question, intent, subject", [
    ("Kiến trúc chùa Linh Ứng Ngũ Hành Sơn có gì nổi bật?", "ARCHITECTURE", "Chùa Linh Ứng Ngũ Hành Sơn"),
    ("Cầu ngói Thanh Toàn có kiến trúc gì?", "ARCHITECTURE", "Cầu ngói Thanh Toàn"),
])
def test_new_subject_and_intent_cases(chat, question, intent, subject):
    _, user = chat
    _, post = user("audit-intent")
    result = post(question)["result"]
    assert result["intent"] == intent
    subjects = result.get("subjects") or result.get("places")
    assert any(subject.casefold() in row["name"].casefold() for row in subjects)
    assert all(subject.casefold() in row["subject"].casefold()
               for row in result.get("knowledge_evidence", []) if row.get("status") == "VERIFIED")

def test_unknown_titled_person_is_not_replaced_by_a_known_secondary_subject(chat):
    _, user = chat
    _, post = user("audit-unresolved-person")
    result = post("Vua Minh Mạng có liên hệ gì với triều Nguyễn?")["result"]
    assert result["intent"] == "RELATIONSHIPS"
    assert result["data_status"] == "UNKNOWN"
    assert result["subjects"] == []
    assert result["knowledge_evidence"] == []
    assert "chưa xác định được nhân vật" in result["answer"].casefold()


def test_structured_multipart_does_not_confirm_unavailable_operational_data(chat):
    _, user = chat
    _, post = user("audit-multipart")
    result = post("Cầu ngói Thanh Toàn có kiến trúc gì, giá vé và giờ mở cửa thế nào?")["result"]
    coverage = {row["label"]: row["status"] for row in result["cognition"]["coverage"]}
    assert coverage["giá vé"] == coverage["giờ mở cửa"] == "MISSING"
    assert result["data_status"] != "VERIFIED"


def test_current_status_does_not_report_padded_or_stale_forecast_as_live():
    from datetime import datetime, timedelta, timezone
    from conversation_engine import ConversationIntelligenceEngine

    today = datetime.now(timezone(timedelta(hours=7))).date()
    journey = {"weather": {"Hải Phòng": [
        {"date": today.isoformat(), "condition": "Chưa có dữ liệu", "code": -1},
        {"date": (today - timedelta(days=1)).isoformat(), "condition": "Quang mây", "code": 0},
    ]}}
    result = ConversationIntelligenceEngine().answer(
        "Hải Phòng hôm nay thế nào?", journey=journey, allow_inline_research=False)
    assert result["intent"] == "CURRENT_STATUS"
    assert result["data_status"] == "UNKNOWN"
    assert "quang mây" not in result["answer"].casefold()


def test_data_integrity_gate_rejects_torn_rows_even_with_one_valid_id(monkeypatch, tmp_path):
    import self_qa_engine as qa

    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "events.jsonl"
    path.write_bytes(b'{"event_id": "v1"}\n{"event_id": "\xff')
    result = qa.audit_unique_ids(path, "event_id")
    assert result["checked"] == 1
    assert result["invalid_records"] == 1
    assert result["passed"] is False


def test_exact_road_leg_uses_measured_distance_when_available(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine, OPEN_API_ADAPTER
    monkeypatch.setattr(OPEN_API_ADAPTER, "route", lambda _: {
        "ok": True, "freshness": {"state": "LIVE"},
        "data": {"routes": [{"distance": 72000, "duration": 5400}]}})
    engine = JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: None)
    result = engine.analyze("QA", "Ngày 1: Đi xe từ Nha Trang đến Đà Lạt\n08:00: Tập trung.\n10:00: Tham quan.")
    leg = result["operations"]["days"][0]["transfer_segments"][0]
    assert leg["status"] == "ROAD_ESTIMATE_AVAILABLE"
    assert leg["origin"] == "Nha Trang" and leg["destination"] == "Đà Lạt"
    assert leg["distance_km"] == 72 and leg["duration_minutes"] == 90
