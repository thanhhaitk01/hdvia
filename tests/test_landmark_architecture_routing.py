"""Source and identity are independent of spelling on standalone site lookups."""

import pytest

from qa.frozen_answer_scope import stopped_review_scope
from selfqa_feedback_loop import offline
from test_conversation_issue59 import chat
from test_reviewed_answer_scopes import answer_frozen, claim


BRIDGE = "poi:thanh-toan-covered-bridge"
PAGODA_BRIDGE = "rec:1536615996111f2ce7c8"


@pytest.mark.parametrize(("question", "intent", "entity_id"), [
    ("Kien truc Cau ngoi Thanh Toan co gi noi bat?", "ARCHITECTURE", BRIDGE),
    ("Kiến trúc Cau ngoi Thanh Toan co gi noi bat?", "ARCHITECTURE", BRIDGE),
    ("Kien truc Cầu ngói Thanh Toàn có gì nổi bật?", "ARCHITECTURE", BRIDGE),
    ("Kien truc Cầu ngói Thanh Toàn co gi noi bat?", "ARCHITECTURE", BRIDGE),
    ("Kiến trúc Cầu ngói Thanh Toàn có gì nổi bật?", "ARCHITECTURE", BRIDGE),
    ("Kien truc Cau ngoi Thanh Toan o Hue co gi noi bat?", "ARCHITECTURE", BRIDGE),
    ("Cau ngoi Thanh Toan", "GENERAL_QA", BRIDGE),
    ("Kien truc Chua Cau Hoi An", "ARCHITECTURE", PAGODA_BRIDGE),
])
def test_standalone_landmark_never_needs_a_journey(chat, monkeypatch, question, intent, entity_id):
    hd, user = chat
    _, post = user("architecture-lookup")

    def unexpected_journey(*_args, **_kwargs):
        pytest.fail("A standalone lookup must not synthesize a tour.")

    monkeypatch.setattr(hd, "_safe_journey_analyze", unexpected_journey)
    payload = post(question)
    result = payload["result"]
    assert result["intent"] == intent
    assert [place["entity_id"] for place in result["places"]] == [entity_id]
    assert not result.get("days")
    assert payload["workspace"]["journey_id"] is None
    assert result["data_status"] in {"UNKNOWN", "REFERENCE"}


@pytest.mark.parametrize("question", [
    "Kiến trúc Cầu ngói Thanh Toàn ở Hà Nội có gì nổi bật?",
    "Kien truc Cau ngoi Thanh Toan o Ha Noi co gi noi bat?",
])
def test_landmark_and_conflicting_locality_ask_for_clarification(chat, question):
    _, user = chat
    _, post = user("architecture-conflict")
    payload = post(question)
    result = payload["result"]
    assert result["data_status"] == "UNKNOWN"
    assert "kiểm tra tên địa điểm và tỉnh" in result["answer"]
    assert not result["places"] and not result["knowledge_evidence"]
    assert payload["workspace"]["journey_id"] is None


@pytest.mark.parametrize("question", [
    "Kiến trúc Cầu ngói Thanh Toàn và giá vé hôm nay?",
    "Kien truc Cau ngoi Thanh Toan va gia ve hom nay?",
])
def test_architecture_and_live_price_are_separate_requirements(chat, question):
    _, user = chat
    _, post = user("architecture-price")
    payload = post(question)
    result = payload["result"]
    assert [place["entity_id"] for place in result["places"]] == [BRIDGE]
    assert {"architecture", "price", "current"} <= set(result["query_contract"]["requested_dimensions"])
    assert "giá vé" in result["answer"] and "chưa đủ" in result["answer"]
    assert result["data_status"] in {"UNKNOWN", "PARTIAL"} and payload["workspace"]["journey_id"] is None
    assert not any(row.get("claim_key") == "price" for row in result["knowledge_evidence"])


def test_architecture_spelling_retains_same_verified_evidence(chat, monkeypatch):
    import json
    import knowledge_layer

    class Ledger:
        def snapshot(self):
            return (json.dumps(row).encode(),)

    class Dispatches:
        def current_many(self, _keys):
            return {}

    _, user = chat
    _, post = user("architecture-authority")
    row = claim("qa:bridge:layout", BRIDGE, "Cầu ngói Thanh Toàn", "topic:27", "ARCHITECTURE",
                "Trong hồ sơ thử, cầu mẫu có lối đi bằng gỗ.", "https://example.invalid/bridge")
    ledger = Ledger()
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    monkeypatch.setattr(knowledge_layer, "postgres_enabled", lambda: True)
    with stopped_review_scope(ledger, Dispatches()):
        for question, status in (
            ("Kiến trúc Cầu ngói Thanh Toàn có gì nổi bật?", "VERIFIED"),
            ("Kien truc Cau ngoi Thanh Toan co gi noi bat?", "VERIFIED"),
            ("Kien truc Cầu ngói Thanh Toàn có gì nổi bật?", "VERIFIED"),
            ("Kien truc Cau ngoi Thanh Toan va gia ve hom nay?", "PARTIAL"),
        ):
            payload = post(question)
            result = payload["result"]
            assert result["intent"] == "ARCHITECTURE"
            assert row["value"] in result["answer"]
            assert result["data_status"] == status
            proof, = result["knowledge_evidence"]
            assert proof["entity_id"] == BRIDGE
            assert proof["claim_key"] == "topic:27" and proof["source_urls"] == row["sources"]
            assert proof["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": 2}]
            if status == "PARTIAL":
                assert "chưa đủ dữ liệu đã kiểm chứng về giá vé" in result["answer"]
            assert payload["workspace"]["journey_id"] is None


def test_empty_synthetic_context_keeps_the_independently_resolved_place(chat, monkeypatch):
    hd, user = chat
    _, post = user("architecture-merge")
    generated = []

    def empty_journey(title, itinerary, **_kwargs):
        generated.append(itinerary)
        return {"title": title, "places": [], "days": [], "weather": {}, "risks": []}, None

    monkeypatch.setattr(hd, "_safe_journey_analyze", empty_journey)
    payload = post("Giúp tôi biết thêm về Cầu ngói Thanh Toàn nhé")
    assert generated == []
    assert [place["entity_id"] for place in payload["result"]["places"]] == [BRIDGE]
    assert not payload["result"].get("days")
    assert payload["workspace"]["journey_id"] is None

    payload = post("Thời tiết ở Cầu ngói Thanh Toàn thế nào?")
    assert generated
    assert [place["entity_id"] for place in payload["result"]["places"]] == [BRIDGE]
    assert payload["workspace"]["journey_id"] is None


@pytest.mark.parametrize("question", [
    "Cầu ngói Thanh Toàn có nét gì nổi bật?",
    "Cau ngoi Thanh Toan co net gi noi bat?",
])
def test_overview_wording_retains_approved_exact_overview_only(answer_frozen, question):
    name = "Cầu ngói Thanh Toàn"
    overview = claim("qa:bridge:overview", BRIDGE, name, "overview", "DESTINATION",
                     "Hồ sơ thử giới thiệu cây cầu là điểm tham quan trong làng.",
                     "https://example.invalid/bridge-overview")
    architecture = claim("qa:bridge:architecture", BRIDGE, name, "topic:27", "ARCHITECTURE",
                         "Hồ sơ kiến trúc thử nêu một lối đi bằng gỗ.",
                         "https://example.invalid/bridge-architecture")
    with offline():
        for hold in ([], [architecture], [{**overview, "status": "REVOKED"}]):
            result = answer_frozen(question, hold)
            assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
        result = answer_frozen(question, [architecture, overview])
        assert overview["value"] in result["answer"]
        assert architecture["value"] not in result["answer"]
        item, = result["knowledge_evidence"]
        assert item["entity_id"] == BRIDGE and item["claim_key"] == "overview"
        assert item["source_urls"] == overview["sources"]


def test_real_tour_preserves_the_requested_order(chat):
    _, user = chat
    _, post = user("architecture-tour")
    payload = post("Huế - Hội An 2 ngày")
    result = payload["result"]
    assert payload["workspace"]["journey_id"] is not None
    assert result["intent"] == "ITINERARY"
    assert [[place["name"] if isinstance(place, dict) else place for place in day["places"]]
            for day in result["days"]] == [["Huế"], ["Hội An"]]
