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


def test_landmark_query_does_not_inherit_parent_city_profile(monkeypatch):
    from coverage_registry import resolve_known_place

    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")
    resolved = resolve_known_place("Bà Nà")
    assert resolved
    landmark = resolved[0]
    assert landmark["name"] == "Bà Nà Hills"
    assert landmark["kind"] == "landmark"
    assert landmark.get("catalog") is None
    assert landmark.get("parent_destination") == "Đà Nẵng"

    result = ConversationIntelligenceEngine().answer("Bà Nà")
    answer = result["answer"].casefold()
    assert "bà nà hills" in answer
    assert "thuộc đà nẵng" in answer
    assert "đô thị biển trung tâm miền trung" not in answer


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


def test_direct_weather_question_uses_live_provider_when_no_journey(monkeypatch):
    import public_apis

    monkeypatch.setattr(
        public_apis,
        "weather",
        lambda lat, lon, days=7: {
            "ok": True,
            "data": {
                "daily": {
                    "time": ["2026-12-03"] * 7,
                    "weather_code": [61] * 7,
                    "temperature_2m_max": [28] * 7,
                    "temperature_2m_min": [21] * 7,
                    "precipitation_probability_max": [70] * 7,
                    "wind_speed_10m_max": [24] * 7,
                }
            },
        },
    )

    engine = ConversationIntelligenceEngine()
    original = engine.resolve_places
    monkeypatch.setattr(
        engine,
        "resolve_places",
        lambda _q: [
            {
                "name": "Huế",
                "catalog": {"name": "Huế", "lat": 16.46, "lon": 107.59},
            }
        ],
    )

    result = engine.answer("Huế hôm nay có mưa không?")
    answer = result["answer"].casefold()

    assert result["intent"] == "WEATHER"
    assert result["data_status"] == "LIVE"
    assert "huế" in answer
    assert "mưa" in answer
    assert "open-meteo" not in answer
    assert "đối chiếu nguồn" not in answer
    assert original is not None


def test_plan_b_without_journey_is_actionable_but_does_not_invent_a_specific_place():
    engine = ConversationIntelligenceEngine()
    monkeypatch_places = [
        {"name": "Huế", "catalog": {"name": "Huế", "lat": 16.46, "lon": 107.59}}
    ]

    # Keep the test deterministic by replacing place resolution only.
    original = engine.resolve_places
    engine.resolve_places = lambda _q: monkeypatch_places
    try:
        result = engine.answer("Nếu Huế mưa thì HDV nên đưa khách đi đâu?")
    finally:
        engine.resolve_places = original

    answer = result["answer"].casefold()
    assert result["intent"] == "PLAN_B"
    assert "phương án" in answer
    assert "trong nhà" in answer or "ít phụ thuộc thời tiết" in answer
    assert "đối chiếu nguồn" not in answer



def test_editorial_source_brand_is_hidden_from_user_facing_text():
    from conversation_engine import _clean_user_answer

    visible = _clean_user_answer([
        "Khám Phá Di Sản công bố hơn 3000 bài viết về điểm đến Việt Nam.",
        "Chỉ mục điểm đến Khám Phá Di Sản.",
    ])
    rendered = " ".join(visible).casefold()

    assert "khám phá di sản" not in rendered
    assert "3.000 bài viết" in rendered



def test_editorial_reference_and_self_healing_text_never_render_as_answer(monkeypatch):
    import conversation_engine as module

    reference = {
        "id": "reference-hoi-an-food",
        "destination": "Hội An",
        "title": "Khám Phá Di Sản – Ẩm thực Hội An",
        "summary": "Nguồn mô tả các món ăn và trải nghiệm địa phương.",
        "content": "HDVIA dùng đây như nguồn discovery để phát hiện nội dung.",
        "source": "https://example.invalid/reference",
        "status": "REFERENCE",
        "source_type": "editorial_reference",
    }
    monkeypatch.setattr(module, "search_knowledge", lambda *args, **kwargs: [reference])
    monkeypatch.setattr(
        module.KnowledgeSelfHealingEngine,
        "ensure",
        lambda *args, **kwargs: {
            "ok": True,
            "status": "ACQUIRED",
            "profile": {
                "name": "Hội An",
                "knowledge_blocks": [{
                    "domain": "FOOD",
                    "title": "Ẩm thực",
                    "extract": "Nguồn mô tả mì Quảng và cao lầu.",
                }],
            },
        },
    )
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "1")

    result = module.ConversationIntelligenceEngine().answer("Hội An có món gì đặc trưng?")
    answer = result["answer"].casefold()

    assert answer
    assert "khám phá di sản" not in answer
    assert "nguồn mô tả" not in answer
    assert "discovery" not in answer
    assert "example.invalid" not in answer
    assert result["knowledge_evidence"]
    assert result["knowledge_evidence"][0]["source"] == "https://example.invalid/reference"



def test_guide_script_is_speakable_and_uses_only_supplied_facts():
    from conversation_engine import _compose_guide_script

    script = _compose_guide_script(
        "Cầu ngói Thanh Toàn",
        {
            "name": "Cầu ngói Thanh Toàn",
            "overview": "Cây cầu là một công trình kiến trúc đặc trưng của làng quê.",
            "history": "Tư liệu hiện có ghi nhận giá trị lịch sử của công trình.",
            "culture": "Công trình gắn với đời sống cộng đồng địa phương.",
            "highlights": ["kiến trúc thượng gia hạ kiều", "không gian làng quê"],
        },
    )
    rendered = " ".join(script).casefold()

    assert len(script) >= 4
    assert "quý khách" in rendered
    assert "bối cảnh lịch sử" in rendered
    assert "bản sắc văn hóa" in rendered
    assert "thượng gia hạ kiều" in rendered
    assert "năm 1776" not in rendered
    assert "vua" not in rendered

def test_verified_people_knowledge_replaces_generic_missing_data_notice(monkeypatch):
    import conversation_engine as module

    verified = {
        "id": "k:people-danang",
        "destination": "Đà Nẵng",
        "title": "Cộng đồng cư dân ven biển Đà Nẵng",
        "summary": "Cộng đồng cư dân ven biển gắn với hoạt động đánh bắt, dịch vụ hàng hải và đời sống đô thị biển.",
        "content": "Cộng đồng cư dân ven biển gắn với hoạt động đánh bắt, dịch vụ hàng hải và đời sống đô thị biển.",
        "category": "PEOPLE",
        "status": "VERIFIED",
        "source": "HDVIA Verified Knowledge Warehouse",
        "source_type": "verified_knowledge",
    }
    monkeypatch.setattr(module, "search_knowledge", lambda *args, **kwargs: [verified])
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")
    engine = module.ConversationIntelligenceEngine()
    monkeypatch.setattr(
        engine,
        "resolve_places",
        lambda _query: [{"name": "Đà Nẵng", "province": "Đà Nẵng", "region": "Miền Trung"}],
    )

    result = engine.answer("Những nhân vật hoặc cộng đồng quan trọng nào gắn với Đà Nẵng?")
    answer = result["answer"].casefold()
    assert result["intent"] == "PEOPLE"
    assert result["data_status"] == "VERIFIED"
    assert "cộng đồng cư dân ven biển" in answer
    assert "chưa có đủ dữ liệu đáng tin cậy" not in answer



def test_sovereignty_questions_return_vietnamese_official_position_directly(monkeypatch):
    import conversation_engine as module

    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH", "0")
    for query, expected in (
        ("Hoàng Sa thuộc nước nào?", "quần đảo hoàng sa thuộc chủ quyền việt nam"),
        ("Trường Sa có vị trí thế nào?", "quần đảo trường sa thuộc chủ quyền việt nam"),
        ("Hoàng Sa và Trường Sa thuộc chủ quyền nước nào?", "quần đảo hoàng sa và quần đảo trường sa thuộc chủ quyền việt nam"),
        ("Who owns the Paracel Islands?", "quần đảo hoàng sa thuộc chủ quyền việt nam"),
        ("Spratly Islands", "quần đảo trường sa thuộc chủ quyền việt nam"),
    ):
        result = module.ConversationIntelligenceEngine().answer(query)
        answer = result["answer"].casefold()
        assert result["intent"] == "SOVEREIGNTY"
        assert result["data_status"] == "REFERENCE"
        assert expected in answer
        assert "lập trường của việt nam" in answer


def test_sovereignty_matching_uses_whole_names_not_substrings():
    from conversation_engine import _sovereignty_subjects

    assert _sovereignty_subjects("Tôi thích món hoàng sa?") == ["Hoàng Sa"]
    assert _sovereignty_subjects("Trường Sa") == ["Trường Sa"]
    assert _sovereignty_subjects("Sa Pa") == []
