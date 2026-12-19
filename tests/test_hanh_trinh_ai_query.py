from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def test_unified_hanh_trinh_ai_ui():
    # The approved chat composer no longer inserts a fixed example question.
    from qa.workspace_layout_fixture import app
    rendered = app.test_client().get("/journey").get_data(as_text=True)
    assert '<h1 id="workspace-title">Trợ lý Hướng dẫn viên</h1>' in rendered
    assert rendered.count('id="journey-chat-form"') == 1
    assert rendered.count('name="query"') == 1
    assert 'placeholder="Nhập câu hỏi, điểm đến hoặc lịch trình"' in rendered
    assert 'data-prompt="Nhập lịch trình hoặc yêu cầu lập hành trình"' in rendered
    assert 'for="query"' in rendered
    assert 'id="hdvia-chat-log"' in rendered

def test_unified_nav_label():
    html=(ROOT/"templates/base.html").read_text(encoding="utf-8")
    assert "Hành Trình AI" in html
    assert "Lập & phân tích hành trình" not in html


def test_hanh_trinh_ai_has_predicted_question_surface():
    from flask import render_template
    from qa.workspace_layout_fixture import app
    from journey_workspace_view import workspace_view
    from chat_context import answer_reliability_notice

    result = {"title": "Tour mẫu", "answer": "Thông tin kiểm thử",
              "data_status": "PARTIAL", "confidence": "LOW",
              "predicted_questions": ["Tìm hiểu Huế"],
              "places": [{"name": "Huế", "lat": 16.4, "lon": 107.6}],
              "days": [{"day": 1, "places": ["Huế"], "estimated_drive_minutes": 45}],
              "weather": {"Huế": [{"date": "2026-12-11", "condition": "Mưa mẫu",
                                    "tmax": 25, "tmin": 20, "rain": 60, "wind": 12}]},
              "plan_b": [{"day": 1, "action": "Dự phòng B mẫu", "plan_c": "Dự phòng C mẫu"}]}
    with app.test_request_context("/journey"):
        html = render_template("journey.html", user={"name": "QA", "role": "GUIDE"},
                               version="fixture", csrf_token="fixture", result=result,
                               journey_error=None, workspace_data=workspace_view(result, 42),
                               reliability_notice=answer_reliability_notice(result))
    assert 'class="ai-reliability-notice"' in html
    assert "Một phần thông tin còn thiếu" in html
    assert 'data-journey-query="Tìm hiểu Huế"' in html
    assert "Mưa mẫu" in html and "mưa 60%" in html
    assert "Dự phòng B mẫu" in html and "Dự phòng C mẫu" in html
    assert "45 phút di chuyển" in html


def test_answer_reliability_notice_does_not_invent_certainty():
    from chat_context import answer_reliability_notice
    for status in ("UNKNOWN", "CANDIDATE", "CANDIDATE_REVIEW", "UNVERIFIED", "CONFLICT"):
        assert "chưa đủ căn cứ" in answer_reliability_notice(
            {"answer": "Mẫu", "data_status": status, "confidence": "HIGH"})
    assert "tham khảo" in answer_reliability_notice(
        {"answer": "Mẫu", "data_status": "REFERENCE"})
    assert "hạn chế" in answer_reliability_notice(
        {"answer": "Mẫu", "data_status": "VERIFIED", "confidence": "LOW"})
    assert answer_reliability_notice({"answer": "Mẫu", "data_status": "VERIFIED", "confidence": "HIGH"}) == ""
    assert answer_reliability_notice({"answer": "Mẫu", "data_status": "LIVE", "confidence": "HIGH"}) == ""
    assert answer_reliability_notice({"answer": "Mẫu", "data_status": "PARTIAL"})
    assert answer_reliability_notice({}) == ""
    assert answer_reliability_notice({"data_status": "UNKNOWN"}) == ""


def test_conversation_reply_exposes_only_plain_reliability_notice():
    import app as hdvia
    result = {"answer": "Thông tin mẫu", "data_status": "UNKNOWN", "confidence": "LOW"}
    with hdvia.app.test_request_context("/api/v1/conversation"):
        response = hdvia._conversation_reply("Mẫu", result, None, "", False).get_json()
    assert response["reliability_notice"] == hdvia.answer_reliability_notice(result)
    assert "chưa đủ căn cứ" in response["reliability_notice"]
    assert response["replace_workspace"] is False
