from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def test_unified_hanh_trinh_ai_ui():
    html=(ROOT/"templates/journey.html").read_text(encoding="utf-8")
    assert "HÀNH TRÌNH AI" in html
    assert 'name="query"' in html
    # The approved chat composer no longer inserts a fixed example question.
    from qa.workspace_layout_fixture import app
    rendered = app.test_client().get("/journey").get_data(as_text=True)
    assert rendered.count('id="journey-chat-form"') == 1
    assert rendered.count('name="query"') == 1
    assert 'placeholder="Gửi tin nhắn"' in rendered
    assert 'for="query"' in rendered
    assert 'id="hdvia-chat-log"' in rendered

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
