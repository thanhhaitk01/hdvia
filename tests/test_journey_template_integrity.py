from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_journey_has_single_content_block():
    text = (ROOT / "templates" / "journey.html").read_text()
    assert text.count("{% block content %}") == 1


def test_journey_post_form_has_csrf_token():
    text = (ROOT / "templates" / "journey.html").read_text()
    assert 'name="csrf_token"' in text


def test_journey_csrf_failure_has_recovery_template():
    text = (ROOT / "app.py").read_text()
    assert 'render_template("journey_csrf_error.html"' in text
    assert (ROOT / "templates" / "journey_csrf_error.html").exists()


def test_hanh_trinh_ai_uses_one_unified_request_composer():
    html = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert "<h1>Hành Trình AI</h1>" in html
    assert 'id="query"' in html
    assert "Một khung trao đổi duy nhất" in html
    assert "Lịch trình</button>" not in html
    assert "Điểm đến</button>" not in html
    assert "Thời tiết</button>" not in html
    assert "Phương án dự phòng</button>" not in html
    # All capabilities remain represented in the integrated result surface.
    for phrase in ("Thời tiết", "Phương án dự phòng", "Thuyết minh", "journey-timeline"):
        assert phrase in html
