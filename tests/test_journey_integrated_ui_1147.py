from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "templates/journey.html").read_text(encoding="utf-8")
CSS = (ROOT / "static/style.css").read_text(encoding="utf-8")


def test_integrated_journey_timeline_surface():
    for token in (
        "journey-timeline", "journey-place-intel", "journey-day-intel",
        "journey-fact-grid", "Điểm nổi bật", "Văn hóa", "Lịch sử",
        "Ẩm thực", "Kinh nghiệm HDV", "weather_by_day", "journey-risk-list",
        "journey-backup-list", "journey-briefing-section",
    ):
        assert token in HTML


def test_integrated_journey_styles_exist():
    for token in ("journey-overview-card", "journey-summary-metrics",
                  "journey-timeline", "journey-day-intel", "journey-fact-grid"):
        assert token in CSS
