from conversation_engine import ConversationIntelligenceEngine


def test_vietnam_wide_place_resolution():
    e=ConversationIntelligenceEngine()
    for q, expected in [("Ninh Bình", "Ninh Bình"), ("Cao Bằng", "Cao Bằng"), ("Phú Quốc", "Phú Quốc"), ("Cà Mau", "Cà Mau")]:
        places=e.resolve_places(q)
        assert places and expected in places[0]["name"]


def test_multi_intent_understanding():
    e=ConversationIntelligenceEngine()
    intents=e.detect_intents("Khách Ấn Độ đi Huế, nếu mưa thì nên thuyết minh và đổi lịch thế nào?")
    assert "WEATHER" in intents
    assert "TOURIST_PROFILE" in intents
    assert "GUIDE_SCRIPT" in intents or "PLAN_B" in intents


def test_predicts_followup_questions():
    e=ConversationIntelligenceEngine()
    q=e.predict_questions("Lăng Khải Định")
    assert len(q)>=3
    assert any("thuyết minh" in x.lower() for x in q)


def test_unknown_does_not_invent_facts():
    e=ConversationIntelligenceEngine()
    r=e.answer("Một địa điểm không có trong kho dữ liệu HDVIA")
    assert r["confidence"] == "LOW"
    assert "chưa có đủ dữ liệu đáng tin cậy" in r["answer"]
def test_high_frequency_landmark_aliases_resolve():
    e = ConversationIntelligenceEngine()
    assert [x["name"] for x in e.resolve_places("Bà Nà lịch sử")] == ["Bà Nà Hills"]
    assert [x["name"] for x in e.resolve_places("Ba Na văn hóa")] == ["Bà Nà Hills"]
    assert [x["name"] for x in e.resolve_places("Linh Ứng văn hóa")] == ["Chùa Linh Ứng Sơn Trà"]


def test_action_intent_priority_for_rain_plan_b():
    e=ConversationIntelligenceEngine()
    r=e.answer("Nếu trời mưa ở Huế thì Plan B là gì?")
    assert r["intent"] == "PLAN_B"
    assert "WEATHER" in r["intents"]


def test_route_phrase_must_cover_mat_bao_lau():
    e=ConversationIntelligenceEngine()
    r=e.answer("Từ Đà Nẵng đi Hội An mất bao lâu?")
    assert r["intent"] == "ROUTE"
    assert "ROUTE" in r["intents"]


def test_explicit_subject_beats_incidental_weather_context():
    e=ConversationIntelligenceEngine()
    assert e.answer("Lịch sử Tháp Bà Ponagar có gì đáng kể? trong mùa mưa")["intent"] == "HISTORY"


def test_explicit_subject_beats_incidental_tourist_context():
    e=ConversationIntelligenceEngine()
    assert e.answer("Cố đô Huế có gì nổi bật? cho khách quốc tế")["intent"] == "DESTINATION"


def test_source_question_gets_knowledge_gap_priority():
    e=ConversationIntelligenceEngine()
    assert e.answer("Nguồn chính thức về Phong Nha – Kẻ Bàng là gì?")["intent"] == "KNOWLEDGE_GAP"


def test_route_without_journey_is_explicit_estimate_not_live():
    e=ConversationIntelligenceEngine()
    r=e.answer("Từ Đà Nẵng đi Hội An mất bao lâu?")
    assert r["intent"] == "ROUTE"
    assert r["data_status"] == "ESTIMATE"
    assert "không phải" in r["answer"].lower()


def test_plan_b_without_live_context_does_not_invent_alternative():
    e=ConversationIntelligenceEngine()
    r=e.answer("Nếu trời mưa ở Huế thì Plan B là gì?")
    assert r["intent"] == "PLAN_B"
    assert r["data_status"] == "UNKNOWN"
    assert "không tự bịa" in r["answer"].lower()


def test_tourist_profile_does_not_stereotype_without_verified_profile():
    e=ConversationIntelligenceEngine()
    r=e.answer("Khách Ấn Độ đến Hội An nên lưu ý gì?")
    assert r["intent"] == "TOURIST_PROFILE"
    assert r["data_status"] == "UNKNOWN"
    assert "không nên suy đoán" in r["answer"].lower()

def test_predicted_followups_remain_anchored_to_current_place():
    e=ConversationIntelligenceEngine()
    q=e.predict_questions(
        "Lăng Khải Định",
        intents=["HISTORY"],
        places=[{"name":"Lăng Khải Định"}],
    )
    assert q
    assert all("lăng khải định" in x.lower() for x in q)
    assert any("câu chuyện" in x.lower() for x in q)


def test_predicted_followup_is_self_contained_for_weather_context():
    e=ConversationIntelligenceEngine()
    q=e.predict_questions(
        "Thời tiết Đà Nẵng",
        intents=["WEATHER"],
        places=[{"name":"Đà Nẵng"}],
    )
    assert q
    assert any("đà nẵng" in x.lower() for x in q)
    assert all(x.strip() for x in q)


def test_current_events_intent_is_not_confused_with_general_festival_history():
    e = ConversationIntelligenceEngine()
    query = "Sự kiện nào đang diễn ra ở Huế hôm nay?"
    intents = e.detect_intents(query)
    assert "CURRENT_EVENTS" in intents
    assert e._primary_intent(query, intents) == "CURRENT_EVENTS"


def test_current_events_without_verified_live_data_are_not_invented():
    e = ConversationIntelligenceEngine()
    result = e.answer("Sự kiện nào đang diễn ra ở Huế hôm nay?")
    assert result["intent"] == "CURRENT_EVENTS"
    assert result["data_status"] == "UNKNOWN"
    assert result["confidence"] == "LOW"
    assert "chưa có thông tin sự kiện mới nhất được xác minh" in result["answer"].lower()
    assert "không nên chốt giờ diễn ra" in result["answer"].lower()


def test_current_events_followups_stay_on_the_event_topic():
    e = ConversationIntelligenceEngine()
    questions = e.predict_questions(
        "Sự kiện nào đang diễn ra ở Huế hôm nay?",
        intents=["CURRENT_EVENTS"],
        places=[{"name": "Huế"}],
    )
    assert questions
    assert any("ban tổ chức" in q.lower() for q in questions)
    assert all("huế" in q.lower() or "sự kiện" in q.lower() for q in questions)

def test_followups_use_resolved_primary_intent_not_incidental_weather_terms():
    e = ConversationIntelligenceEngine()
    e.resolve_places = lambda _query: [{"name": "Tháp Bà Ponagar"}]
    query = "Lịch sử Tháp Bà Ponagar có gì đáng kể? trong mùa mưa"
    result = e.answer(query)
    assert result["intent"] == "HISTORY"
    questions = result["predicted_questions"]
    assert questions
    assert any("câu chuyện" in q.lower() for q in questions)
    assert not any("thời tiết" in q.lower() or "mưa" in q.lower() for q in questions)
    assert all("tháp bà ponagar" in q.lower() for q in questions)


def test_followups_use_current_events_primary_intent():
    e = ConversationIntelligenceEngine()
    result = e.answer("Sự kiện nào đang diễn ra ở Huế hôm nay?")
    assert result["intent"] == "CURRENT_EVENTS"
    assert any("ban tổ chức" in q.lower() for q in result["predicted_questions"])

def test_current_events_guard_also_applies_when_journey_context_exists():
    e = ConversationIntelligenceEngine()
    e.resolve_places = lambda _query: []
    journey = {
        "title": "Huế 2 ngày",
        "places": [{"name": "Huế"}],
        "days": [{"day": 1, "place": "Huế"}],
        "weather": {},
    }
    result = e.answer("Sự kiện nào đang diễn ra ở đây hôm nay?", journey=journey)
    assert result["intent"] == "CURRENT_EVENTS"
    assert result["data_status"] == "UNKNOWN"
    assert "huế" in result["answer"].lower()
    assert "chưa có thông tin sự kiện mới nhất được xác minh" in result["answer"].lower()
