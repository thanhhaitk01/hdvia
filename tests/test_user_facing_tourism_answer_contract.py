"""HDVIA user-facing answer contract.

The user sees results, not retrieval/QA internals. This contract checks both
semantic intent and visible-answer hygiene across representative tourism
questions.
"""
from __future__ import annotations

import re

from conversation_engine import ConversationIntelligenceEngine


CASES = [
    ("Bạc Liêu ở đâu?", "GEOGRAPHY", ("bạc liêu",)),
    ("Di sản là gì?", "GENERAL_QA", ("di sản",)),
    ("Di sản văn hóa là gì?", "GENERAL_QA", ("di sản văn hóa",)),
    ("Huế có gì?", "DESTINATION", ("huế",)),
    ("Nhà hát Lớn Hà Nội có gì để thuyết minh?", "GUIDE_SCRIPT", ("nhà hát", "hà nội")),
    ("Cầu ngói Thanh Toàn có gì đặc biệt?", "DESTINATION", ("cầu ngói thanh toàn",)),
    ("Huế hôm nay có mưa không?", "WEATHER", ("huế",)),
    ("Đà Nẵng đi Huế bao xa?", "ROUTE", ("đà nẵng", "huế")),
    ("Nếu Huế mưa thì HDV nên đưa khách đi đâu?", "PLAN_B", ("huế",)),
    ("Huế có món gì đặc trưng?", "FOOD", ("huế",)),
    ("Huế có lễ hội gì?", "FESTIVAL", ("huế",)),
    ("Cố đô Huế có giá trị lịch sử gì?", "HISTORY", ("huế",)),
]

INTERNAL_TERMS = (
    "discovery", "đối chiếu nguồn", "trạng thái nguồn", "warehouse",
    "retrieval", "candidate", "provider error", "provider", "query contract",
    "knowledge evidence", "self-healing", "coverage registry",
    "source registry", "routing boundary", "knowledge boundary",
    "hdvia đã nhận diện", "hdvia đã dùng dữ liệu",
)


def test_representative_tourism_answers_are_semantic_and_user_facing():
    engine = ConversationIntelligenceEngine()
    failures = []

    for query, expected_intent, required_terms in CASES:
        result = engine.answer(query)
        answer = str(result.get("answer", "")).strip()
        actual = str(result.get("intent", ""))

        if not answer:
            failures.append((query, "empty_answer", result))
            continue

        if actual != expected_intent and not (
            expected_intent == "DESTINATION" and actual == "TOURISM"
        ):
            failures.append((query, f"intent={actual}, expected={expected_intent}", answer))

        normalized = answer.casefold()
        leaked = [term for term in INTERNAL_TERMS if term in normalized]
        if leaked:
            failures.append((query, f"internal_terms={leaked}", answer))

        if not any(term.casefold() in normalized for term in required_terms):
            failures.append((query, f"missing_context={required_terms}", answer))

    assert not failures, "\n".join(repr(item) for item in failures[:12])


def test_short_location_question_does_not_become_a_data_status_message():
    engine = ConversationIntelligenceEngine()
    result = engine.answer("Bạc Liêu ở đâu?")
    answer = str(result.get("answer", "")).strip().casefold()

    assert answer
    assert "chưa có đủ tri thức" not in answer
    assert "trạng thái nguồn" not in answer
    assert "discovery" not in answer
    assert re.search(r"bạc liêu", answer)


def test_concept_question_does_not_retrieve_an_unrelated_destination():
    engine = ConversationIntelligenceEngine()
    result = engine.answer("Di sản là gì?")
    answer = str(result.get("answer", "")).strip().casefold()

    assert answer
    assert "di sản" in answer
    assert "hà nội" not in answer
    assert "huế" not in answer
    assert "đà nẵng" not in answer
