from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def test_unified_hanh_trinh_ai_ui():
    html=(ROOT/"templates/journey.html").read_text(encoding="utf-8")
    assert "HÀNH TRÌNH AI" in html
    assert 'name="query"' in html
    assert "Đà Nẵng mùa này có mưa không?" in html

def test_unified_nav_label():
    html=(ROOT/"templates/base.html").read_text(encoding="utf-8")
    assert "Hành Trình AI" in html
    assert "Lập & phân tích hành trình" not in html


def test_hanh_trinh_ai_has_predicted_question_surface():
    html=(ROOT/"templates/journey.html").read_text(encoding="utf-8")
    assert "CÂU HỎI GỢI Ý" in html
    assert "predicted_questions" in html
    assert "Độ tin cậy" in html
    assert "ẢNH HƯỞNG THỜI TIẾT ĐẾN HÀNH TRÌNH" in html
    assert "Plan C" in html
    assert "estimated_drive_minutes" in html



def test_followup_questions_keep_previous_query_context():
    from conversation_engine import ConversationIntelligenceEngine

    engine = ConversationIntelligenceEngine()
    previous = "Nếu Huế mưa thì nên đổi lịch tham quan thế nào?"
    suggestions = engine.predict_questions(
        previous,
        intents=["WEATHER"],
        places=[{"name": "Huế"}],
    )

    assert suggestions
    assert all(previous in suggestion for suggestion in suggestions)
    assert all("Huế" in suggestion for suggestion in suggestions)


def test_followup_questions_without_place_still_keep_topic_context():
    from conversation_engine import ConversationIntelligenceEngine

    engine = ConversationIntelligenceEngine()
    previous = "Khách quốc tế cần lưu ý gì khi tham quan di tích?"
    suggestions = engine.predict_questions(
        previous,
        intents=["CULTURE"],
        places=[],
    )

    assert suggestions
    assert all(previous in suggestion for suggestion in suggestions)
