from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def test_v185_location_context_endpoint_exists():
    app=(ROOT/'app.py').read_text(encoding='utf8')
    assert '/api/v1/location-context' in app
    assert 'nearest_destination' in app

def test_v185_home_has_location_aware_shell():
    # Approved fixed PC/mobile artwork supersedes automatic location backgrounds.
    from flask import render_template
    from qa.workspace_layout_fixture import app
    with app.test_request_context("/"):
        html = render_template("home.html", user=None, version="fixture")
    assert 'data-hdvia-location-background="disabled"' in html
    assert 'hdvia-1-0-approved-shell.css' in html
    css = (ROOT/'static/hdvia-1-0-approved-shell.css').read_text(encoding='utf8')
    assert 'hdvia-home-desktop-approved-v1.webp' in css
    assert 'hdvia-home-mobile-approved-v1.webp' in css
    assert '@media(max-width:800px)' in css
    for asset in ('hdvia-home-desktop-approved-v1.webp', 'hdvia-home-mobile-approved-v1.webp'):
        assert (ROOT/'static/optimized'/asset).is_file()
    assert 'id="hdvia-home-title"' in html


def test_v185_navigation_is_consolidated():
    from flask import render_template
    from qa.workspace_layout_fixture import app
    with app.test_request_context("/"):
        home = render_template("home.html", user=None, version="fixture")
    assert home.count('class="hdvia-path-card ') == 4
    assert 'action="/tro-ly-huong-dan-vien"' in home and 'name="q"' in home
    for href in ('/tro-ly-huong-dan-vien?mode=journey', '/tro-ly-huong-dan-vien?mode=ask',
                 '/tro-ly-huong-dan-vien?mode=narration', '/kho-nghe', '/tai-khoan',
                 '/tai-khoan/xac-minh-huong-dan-vien', '/dang-nhap', '/dang-ky'):
        assert 'href="'+href+'"' in home
    for retired in ('/tro-ly-ai', '/quy-chuan', 'Thời tiết &amp; Cảnh báo', 'Điểm đến &amp; thông tin'):
        assert retired not in home
    journey = app.test_client().get("/journey").get_data(as_text=True)
    assert 'journey-page hdvia-workspace-a' in journey
    assert 'class="workspace-a-context"' in journey
    assert '<aside class="side">' not in journey
    assert 'href="/kho-nghe"' in journey and 'href="/tai-khoan"' in journey
