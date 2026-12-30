"""Keep the sour-food adjective distinct from an unindexed pagoda name."""
from unicodedata import normalize

import pytest

from knowledge_recognition import classify_topics, recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen


@pytest.mark.parametrize("q,entity", [
    ("Vì sao ở Hạ Long sữa chua trân châu được dọn riêng?", "dst:ha-long"),
    ("Đồ chua kẹp bánh mì ở TP. Hồ Chí Minh gồm gì?", "dst:ho-chi-minh-city"),
    ("Ở Huế, ăn đồ chua kèm món gì?", "dst:hue"),
    ("Ở Huế, đồ chua muối kiểu nào?", "dst:hue"),
    ("Tại Huế, sữa  chua trân châu khác đồ chua kẹp bánh mì thế nào?", "dst:hue"),
])
def test_food_words_preserve_the_city_and_food_topic(q, entity):
    for question in (q, normalize("NFD", q.upper())):
        result = recognize(question)
        assert result["status"] == "RECOGNIZED"
        assert not result["unresolved_specific"] and not result["ambiguities"]
        assert [e["entity_id"] for e in result["entities"]] == [entity]
        for topics in (result["topics"], classify_topics(question)):
            assert "topic:26" in topics and "topic:21" not in topics


@pytest.mark.parametrize("q", [
    "Hạ Long có sữa chua trân châu kiểu nào?",
    "Đồ chua kẹp bánh mì ở TP. Hồ Chí Minh là gì?",
])
def test_empty_ledger_does_not_create_a_food_answer_or_request_the_city(q, answer_frozen):
    with offline():
        result = answer_frozen(q, [])
    assert (result.get("scope_resolution") or {}).get("state") != "UNRESOLVED_IDENTITY"
    assert result["data_status"] == "UNKNOWN"
    assert not result["knowledge_evidence"]
    assert set(result["sources"]) <= {"HDVIA Coverage Registry"}


@pytest.mark.parametrize("phrase", [
    "sửa chùa Mẫu Lạ", "sửa chua Mẫu Lạ", "sua chua Mau La", "do chua Mau La",
    "bản đồ chua Mẫu Lạ", "sơ đồ chua Mẫu Lạ", "tín đồ chua Mẫu Lạ", "đồ chùa Mẫu Lạ",
    "sữa, chua Mẫu Lạ", "sữa. Chua Mẫu Lạ", "đồ\nchua Mẫu Lạ",
])
def test_ambiguous_words_do_not_erase_a_possible_site(phrase):
    q = f"Ở Huế, {phrase} như thế nào?"
    assert recognize(q)["status"] == "UNRESOLVED_SPECIFIC"
    assert "topic:21" in classify_topics(q)


@pytest.mark.parametrize("site", ["chùa Mẫu Lạ", "chua Mau La"])
def test_only_the_food_occurrence_is_skipped(site):
    for q in (f"Sữa chua trân châu gần {site} ở Huế?", f"Ở Huế, gần {site} có đồ chua kẹp bánh mì?"):
        result = recognize(q)
        assert result["unresolved_specific"] == [site.split()[0]]
        assert {"topic:26", "topic:21"} <= set(result["topics"])


def test_recognized_pagoda_keeps_its_own_identity():
    result = recognize("Ăn sữa chua trân châu gần Chùa Thiên Ấn được không?")
    assert [e["entity_id"] for e in result["entities"]] == ["poi:thien-an-pagoda-quang-ngai"]
    assert not result["unresolved_specific"]
    assert {"topic:26", "topic:21"} <= set(result["topics"])


def test_unresolved_pagoda_still_gates_the_answer(answer_frozen):
    with offline():
        result = answer_frozen("Ở Huế, ăn sữa chua gần chùa Mẫu Lạ được không?", [])
    assert result["scope_resolution"]["state"] == "UNRESOLVED_IDENTITY"
    assert not result["knowledge_evidence"]
