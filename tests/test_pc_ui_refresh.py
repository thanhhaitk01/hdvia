from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_journey_page_uses_one_shared_input_and_integrated_result():
    html = (ROOT / 'templates' / 'journey.html').read_text(encoding='utf-8')
    assert 'journey-layout' in html
    assert 'name="query"' in html
    assert 'name="itinerary"' not in html
    assert 'journey-overview-card' in html
    assert 'journey-timeline' in html
    assert 'CÂU HỎI GỢI Ý' in html


def test_base_loads_responsive_and_unified_journey_styles():
    base = (ROOT / 'templates' / 'base.html').read_text(encoding='utf-8')
    for stylesheet in ('hdvia-responsive-hotfix.css', 'hdvia-pc-background.css', 'hdvia-journey-unified.css'):
        assert stylesheet in base
        assert (ROOT / 'static' / stylesheet).exists()


def test_journey_result_has_distinct_mobile_friendly_sections():
    html = (ROOT / 'templates' / 'journey.html').read_text(encoding='utf-8')
    for token in ('journey-place-intel', 'journey-integrated-section', 'journey-risk-list', 'journey-backup-list'):
        assert token in html
