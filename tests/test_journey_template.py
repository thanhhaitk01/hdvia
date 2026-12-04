from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_journey_template_renders_unified_vietnamese_result_sections():
    html = (ROOT / "templates/journey.html").read_text(encoding="utf-8")
    for token in (
        "result.days", "weather_by_day", "weather_impact", "Thời tiết",
        "Cảnh báo", "Trợ lý thuyết minh", "Phương án dự phòng",
        "journey-timeline", "journey-place-intel", "journey-fact-grid",
        "estimated_drive_minutes", "PIXEL_VERIFIED", "/api/v1/place-image?name=",
    ):
        assert token in html


def test_journey_template_avoids_old_technical_labels():
    html = (ROOT / "templates/journey.html").read_text(encoding="utf-8")
    assert "Tour Briefing cho HDV" not in html
    assert "Plan B theo ngày" not in html


def test_journey_analysis_is_one_integrated_surface():
    html = (ROOT / "templates/journey.html").read_text(encoding="utf-8")
    for token in ("journey-overview-card", "journey-timeline", "journey-place-intel",
                  "journey-integrated-section", "journey-risk-list",
                  "journey-backup-list", "journey-briefing-section"):
        assert token in html
    assert "destinations.html" not in html


def test_journey_template_does_not_render_raw_result_json():
    html = (ROOT / "templates/journey.html").read_text(encoding="utf-8")
    assert "tojson" not in html
    assert "{{result.weather}}" not in html
    assert "{{result.risk_map}}" not in html
    assert "{{result.risks}}" not in html
    assert "result.places|map(attribute='name')|join(' → ')" in html


def test_journey_template_unifies_destination_and_briefing():
    html = (ROOT / "templates/journey.html").read_text(encoding="utf-8")
    assert "journey-place-intel" in html
    assert "journey-fact-grid" in html
    assert "data-place-image" in html
    assert "journey-briefing-section" in html
    assert "destinations.html" not in html


def test_journey_exposes_weather_confidence_and_fallback_content():
    html = (ROOT / "templates/journey.html").read_text(encoding="utf-8")
    assert "Độ tin cậy" in html
    assert "Ảnh hưởng thời tiết đến hành trình" in html
    assert "Phương án bổ sung" in html
    assert "Câu hỏi gợi ý:" in html
