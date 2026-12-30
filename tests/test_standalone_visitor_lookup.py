"""Standalone visitor questions must not acquire an itinerary as a side effect."""
import pytest

from test_conversation_issue59 import chat
from test_reviewed_answer_scopes import answer_frozen


@pytest.mark.parametrize("message,intent,word", [
    ("O Hoi An thanh toan ve bang the duoc khong?", "SERVICE", "nơi bán"),
    ("Ở Hội An thanh toán vé bằng thẻ được không?", "SERVICE", "nơi bán"),
    ("Khách qua cầu ngói Thanh Toàn có ghế ngồi không?", "ACCESSIBILITY", "ghế ngồi"),
    ("Qua cau ngoi Thanh Toan co ghe ngoi khong?", "ACCESSIBILITY", "ghế ngồi"),
    ("Hue co le hoi nao tieu bieu?", "FESTIVAL", "lễ hội"),
    ("Gioi thieu cho khach nghe ve cau ngoi Thanh Toan.", "GUIDE_SCRIPT", "Thanh Toàn"),
    ("Ngu dan o lang chai nao cua Da Nang lam nuoc mam?", "PEOPLE", "cộng đồng ven biển"),
])
def test_standalone_lookup_never_builds_or_saves_tour(chat, monkeypatch, message, intent, word):
    hd, user = chat
    uid, post = user("standalone")

    def unexpected(*args, **kwargs):
        pytest.fail("Standalone lookups must not invoke Journey Intelligence")

    monkeypatch.setattr(hd, "_safe_journey_analyze", unexpected)
    direct = hd.conversation_engine.answer(message, allow_inline_research=False)
    assert direct["intent"] == intent
    response = post(message)
    assert response["result"]["intent"] == intent
    assert word in response["answer"]
    assert not response["result"].get("days")
    assert not response["workspace"]["journey_id"]
    conn = hd.db()
    try:
        assert not conn.execute("SELECT id FROM journeys WHERE user_id=?", (uid,)).fetchall()
    finally:
        conn.close()


def test_food_topic_switch_uses_named_place_and_lost_context_does_not(chat):
    _, user = chat
    _, post = user("food-scope")
    lead = post("Ninh Bình ở đâu?")
    switched = post("Ẩm thực Đà Nẵng có món nào?", lead["context_token"])
    assert "Đà Nẵng" in switched["answer"] and "Ninh Bình" not in switched["answer"]
    lost = post("Ẩm thực thì sao?")
    assert "Ninh Bình" not in lost["answer"]
    assert lost["result"].get("data_status", "UNKNOWN") == "UNKNOWN"


def test_unaccented_landmark_name_is_not_a_payment_request(chat):
    _, user = chat
    _, post = user("proper-name")
    response = post("Cau ngoi Thanh Toan co phai o Da Nang khong?")
    assert response["result"]["intent"] == "GENERAL_QA"
    assert "địa phương" in response["answer"] and "nơi bán" not in response["answer"]


def test_historical_event_keeps_history_intent(chat):
    hd, _ = chat
    answer = hd.conversation_engine.answer("Những sự kiện lịch sử nào gắn với Hội An?",
                                           allow_inline_research=False)
    assert answer["intent"] == "HISTORY"


@pytest.mark.parametrize("scenario", ["seating", "roof", "wrong-site", "revoked"])
def test_only_published_seating_at_exact_site_is_cited(answer_frozen, monkeypatch, scenario):
    from test_r2_architecture import architecture

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    site = "Cầu ngói Thanh Toàn"
    identity = "poi:thanh-toan-covered-bridge" if scenario != "wrong-site" else "qa:other-bridge"
    fact = "Hồ sơ thử xác nhận ghế ngồi ở hai bên cầu."
    part = (fact, "bridge", "seats", "DESIGN", {})
    if scenario == "roof":
        part = ("Hồ sơ thử mô tả một mái ngói.", "bridge", "roof", "MATERIAL", {})
    record = architecture(identity, site, "qa:seat-review", 4, [part])
    if scenario == "revoked":
        record["status"] = "REVOKED"
    response = answer_frozen("Khách qua cầu ngói Thanh Toàn có ghế ngồi không?", [record])
    if scenario == "seating":
        assert response["data_status"] == "VERIFIED"
        evidence, = response["knowledge_evidence"]
        assert evidence["fact"] == fact and evidence["entity_id"] == identity
        assert evidence["source_urls"] == record["sources"]
        assert evidence["claim_revisions"] == [{"knowledge_id": record["knowledge_id"], "revision": 4}]
    else:
        assert response["data_status"] == "UNKNOWN" and not response["knowledge_evidence"]
