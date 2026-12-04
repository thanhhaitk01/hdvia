from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def test_v185_location_context_endpoint_remains_available():
    app=(ROOT/'app.py').read_text(encoding='utf8')
    assert '/api/v1/location-context' in app
    assert 'nearest_destination' in app


def test_home_uses_current_hdvia_landing_shell():
    home=(ROOT/'templates/home.html').read_text(encoding='utf8')
    base=(ROOT/'templates/base.html').read_text(encoding='utf8')
    assert 'hdvia-landing-hero' in home
    assert 'hdvia-home-search' in home
    assert 'hdvia-four-paths' in home
    assert 'Hành Trình AI' in base


def test_navigation_routes_destination_discovery_into_hanh_trinh_ai():
    base=(ROOT/'templates/base.html').read_text(encoding='utf8')
    home=(ROOT/'templates/home.html').read_text(encoding='utf8')
    journey=(ROOT/'templates/journey.html').read_text(encoding='utf8')
    assert '/tro-ly-ai' not in base
    assert 'Thời tiết & Cảnh báo' not in base
    assert 'Hành Trình AI' in base
    assert 'Điểm đến & thông tin' not in base
    assert 'href="/journey"' in home
    assert 'Một giao diện duy nhất' in journey
