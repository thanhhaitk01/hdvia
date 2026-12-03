from conversation_engine import ConversationIntelligenceEngine


def test_elliptical_followup_inherits_active_journey_places():
    e = ConversationIntelligenceEngine()
    journey = {
        "title": "Đà Nẵng – Hội An – Huế",
        "places": [
            {"name": "Đà Nẵng"},
            {"name": "Hội An"},
            {"name": "Huế"},
        ],
        "days": [
            {"day": 1, "place": "Đà Nẵng"},
            {"day": 2, "place": "Hội An"},
            {"day": 3, "place": "Huế"},
        ],
    }
    result = e.answer("Còn câu chuyện nào hay để kể cho khách?", journey=journey)
    names = [p["name"] for p in result["places"]]
    assert names == ["Đà Nẵng", "Hội An", "Huế"]
    assert result["query"] == "Còn câu chuyện nào hay để kể cho khách?"


def test_elliptical_followup_without_places_uses_day_context():
    e = ConversationIntelligenceEngine()
    journey = {
        "title": "Huế 3 ngày",
        "days": [
            {"day": 1, "text": "Đến Huế và tham quan Đại Nội", "place": "Huế"},
            {"day": 2, "text": "Tham quan Lăng Khải Định", "place": "Lăng Khải Định"},
        ],
    }
    places = e._journey_context_places(journey)
    assert [p["name"] for p in places] == ["Huế", "Lăng Khải Định"]


def test_contextual_followup_keeps_primary_intent():
    e = ConversationIntelligenceEngine()
    journey = {
        "places": [{"name": "Huế"}],
        "days": [{"day": 1, "place": "Huế"}],
    }
    result = e.answer("Nếu trời mưa thì sao?", journey=journey)
    assert result["intent"] == "PLAN_B"
    assert result["places"][0]["name"] == "Huế"


def test_context_does_not_override_explicit_new_place():
    e = ConversationIntelligenceEngine()
    journey = {"places": [{"name": "Huế"}]}
    result = e.answer("Thời tiết Đà Nẵng hôm nay?", journey=journey)
    assert result["places"]
    assert result["places"][0]["name"] == "Đà Nẵng"
