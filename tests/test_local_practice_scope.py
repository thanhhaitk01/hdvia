"""Exact evidence and geographic scope for community practices."""
import pytest

from answer_recovery import local_practice_target
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


BELIEF = "Ngư dân Cần Giờ gửi gắm ước nguyện gì vào lễ Tri Ân Mẫu?"
RITUAL = "Lễ rước Tri Ân Mẫu ở Cần Giờ có nét gì đặc trưng?"
TRADE = "Diêm dân Cần Giờ tại Thành phố Hồ Chí Minh làm muối như thế nào?"
FARM = "Nghề nông của người dân ở đảo Lý Sơn tại tỉnh Quảng Ngãi là gì?"


def practice(q, text):
    recognition = recognize(q)
    _, topic, domain, _ = local_practice_target(q, recognition)
    local, subject = recognition["entities"][0], recognition["entities"][-1]
    row = claim("sample:practice", subject["entity_id"], subject["name"], topic, domain, text)
    if domain == "PEOPLE":
        row.update(claim_subject=local["name"], claim_slot="community:" + {
            "Cần Giờ": "can-gio", "Lý Sơn": "ly-son"}[local["name"]])
    return row | {"question": q}


@pytest.mark.parametrize(("q", "value", "intent"), [
    (BELIEF, "Ngư dân Cần Giờ gửi ước nguyện mẫu vào lễ Tri Ân Mẫu.", "RELIGION"),
    (RITUAL, "Tại Cần Giờ, lễ rước Tri Ân Mẫu đi qua cổng Mẫu.", "CULTURE"),
    (TRADE, "Ở Cần Giờ, Thành phố Hồ Chí Minh, diêm dân dẫn nước vào ruộng muối mẫu.", "PEOPLE"),
    (FARM, "Việc mẫu là một nghề nông của người dân trên đảo Lý Sơn, tỉnh Quảng Ngãi.", "PEOPLE"),
])
def test_practice_keeps_one_reconciled_question_with_its_sources(answer_frozen, q, value, intent):
    row = practice(q, value)
    with offline():
        result = answer_frozen(q, [row])
        assert result["intent"] == intent and result["data_status"] == "VERIFIED"
        assert result["answer"] == value and result["sources"] == row["sources"]
        assert result["knowledge_evidence"][0]["claim_ids"] == [row["knowledge_id"]]
        other = row | {"knowledge_id": "sample:other", "value": value.replace("mẫu", "khác")}
        for rows in ([row, other], [other, row], []):
            rejected = answer_frozen(q, rows)
            assert rejected["data_status"] == "UNKNOWN" and not rejected["knowledge_evidence"]


@pytest.mark.parametrize("edit", [
    {"claim_subject": "Người dân"}, {"claim_slot": "community:other"}, {"claim_slot": "person:sample"}, {"question": FARM},
    {"value": "Diêm dân dẫn nước vào ruộng muối ở Cần Giờ."},
    {"value": "Diêm dân Cần Giờ, Thành phố Hồ Chí Minh có truyền thống làm muối."},
    {"value": "Người dân Cần Giờ, Thành phố Hồ Chí Minh dẫn nước vào ruộng muối."},
    {"entity_id": "adm:51"}, {"entity": "Huế"}, {"related_entity_id": "adm:79"}, {"event_year": 2000},
    {"publication_authorized": False}, {"status": "REVOKED"}, {"sources": []},
])
def test_local_activity_cannot_assume_an_administrative_or_generic_source(answer_frozen, edit):
    row = practice(TRADE, "Ở Cần Giờ, Thành phố Hồ Chí Minh, diêm dân dẫn nước vào ruộng muối mẫu.")
    with offline():
        result = answer_frozen(TRADE, [row | edit])
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


@pytest.mark.parametrize(("question", "value"), [
    (BELIEF, "Ngư dân Cần Giờ gửi ước nguyện mẫu vào lễ Tri Ân Mẫu."),
    (RITUAL, "Tại Cần Giờ, lễ rước Tri Ân Mẫu đi qua cổng Mẫu."),
])
def test_named_practice_cannot_use_broader_city_topic_or_another_ritual(answer_frozen, question, value):
    row = practice(question, value)
    with offline():
        for edit in ({"entity_id": "adm:79", "entity": "Thành phố Hồ Chí Minh"},
                     {"value": value.replace("Tri Ân Mẫu", "Đèn Mẫu")}, {"question": "Cần Giờ có lễ gì?"}):
            assert not answer_frozen(question, [row | edit])["knowledge_evidence"]
        assert not answer_frozen(question.replace("Tri Ân Mẫu", "Đèn Mẫu"), [row])["knowledge_evidence"]


@pytest.mark.parametrize("question", [
    "Cần Giờ ở thành phố nào?", TRADE.replace("Thành phố Hồ Chí Minh", "tỉnh Quảng Ngãi"),
    "Lễ rước Tri Ân Mẫu ở Cần Giờ năm 2025 có nét gì đặc trưng?",
    "So sánh ngư dân Cần Giờ và ngư dân Lý Sơn.",
    "Lễ rước Tri Ân Mẫu ở Cần Giờ hôm nay có gì đặc biệt?",
])
def test_other_intents_do_not_match_community_practice(question):
    assert local_practice_target(question, recognize(question)) is None


@pytest.mark.parametrize("question", [BELIEF, RITUAL, TRADE, FARM])
@pytest.mark.parametrize("suffix", ["?", "？", "."])
def test_unanswered_prompt_cannot_be_its_own_source(answer_frozen, question, suffix):
    with offline():
        row = practice(question, question.rstrip("?") + suffix)
        assert answer_frozen(question, [row])["data_status"] == "UNKNOWN"
