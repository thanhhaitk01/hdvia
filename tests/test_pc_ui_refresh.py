from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_journey_uses_one_shared_result_structure_for_desktop_and_mobile():
    html = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")

    # The unified template is intentionally shared across viewport sizes.
    for selector in (
        "journey-overview-card",
        "journey-timeline",
        "journey-day-intel",
        "journey-place-intel",
        "journey-fact-grid",
    ):
        assert selector in html

    assert "journey-desktop-result" not in html
    assert "journey-mobile-legacy" not in html


def test_journey_result_layout_adapts_at_tablet_and_mobile_breakpoints():
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")

    assert "@media(max-width:900px)" in css
    assert "@media(max-width:650px)" in css
    assert ".journey-summary-metrics{grid-template-columns:repeat(2,1fr)}" in css
    assert ".journey-day-intel{grid-template-columns:72px 1fr;gap:8px}" in css
    assert ".journey-place-intel{grid-template-columns:1fr}" in css


def test_journey_does_not_keep_obsolete_desktop_mobile_visibility_switches():
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")

    assert ".journey-desktop-result{display:none !important}" not in css
    assert ".journey-mobile-legacy{display:block}" not in css
    assert ".journey-mobile-legacy{display:none !important}" not in css
