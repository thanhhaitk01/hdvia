import pytest

from test_conversation_issue59 import chat
from test_r2_architecture import architecture
from test_reviewed_answer_scopes import answer_frozen


SITE = "Cầu Rồng"
QUESTION = f"Ở {SITE} có ghế ngồi cho khách không?"


@pytest.mark.parametrize("excerpt", [
    "Cầu Sông Mẫu có ghế ngồi hai bên cầu.",
    "Trước đợt tu sửa, hai bên cầu có ghế ngồi.",
    "Đơn vị quản lý đang đề xuất bố trí ghế ngồi trên cầu.",
    "Bãi đỗ xe cạnh cầu có ghế ngồi cho khách.",
    "Chưa xác minh được trên cầu có ghế ngồi hay không.",
    "Trên cầu có ghế ngồi, nhưng ghế đã được tháo dỡ.",
])
def test_seating_requires_an_affirmative_current_site_proposition(monkeypatch, answer_frozen, excerpt):
    from knowledge_recognition import recognize

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    entity, = recognize(QUESTION)["entities"]
    claim = architecture(entity["entity_id"], SITE, "qa:visit-seating", 3,
                         [(excerpt, "bridge", "seats", "DESIGN", {})])
    result = answer_frozen(QUESTION, [claim])
    assert result["data_status"] == "UNKNOWN"
    assert result["knowledge_evidence"] == []


def test_seating_keeps_supported_fact_but_reports_unproven_capacity(monkeypatch, answer_frozen):
    from knowledge_recognition import recognize

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    entity, = recognize(QUESTION)["entities"]
    fact = f"{SITE} có ghế ngồi trên cầu."
    claim = architecture(entity["entity_id"], SITE, "qa:visit-capacity", 5,
                         [(fact, "bridge", "seats", "DESIGN", {})])
    result = answer_frozen(f"{SITE} có ghế ngồi cho 40 khách không?", [claim])
    assert result["data_status"] == "PARTIAL"
    assert fact in result["answer"] and "sức chứa" in result["answer"]
    evidence, = result["knowledge_evidence"]
    assert evidence["entity_id"] == entity["entity_id"]
    assert evidence["source_urls"] == claim["sources"]
    assert evidence["claim_revisions"] == [{"knowledge_id": claim["knowledge_id"], "revision": 5}]


@pytest.mark.parametrize("query,intent,forbidden", [
    ("Cau ngoi Thanh Toan bang go hay bang da?", None, "nơi bán"),
    ("Tôi có thể trả tiền mua vé Tràng An bằng thẻ không?", "SERVICE", None),
    ("Su kien lich su nao gan voi Ha Noi?", "HISTORY", None),
    ("Ban gioi thieu cho doan nghe ve Lang Tu Duc duoc khong?", "GUIDE_SCRIPT", None),
    ("Làng chài nào sản xuất nước mắm ở Phú Quốc?", "PEOPLE", None),
])
def test_lookup_routing_without_synthetic_days(chat, query, intent, forbidden):
    _, user = chat
    _, post = user("scope-regression")
    result = post(query)
    if intent:
        assert result["result"]["intent"] == intent
    if forbidden:
        assert forbidden not in result["answer"]
    assert not result["result"].get("days")
    assert not result["workspace"].get("journey_id")
