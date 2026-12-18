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
    assert 'hdvia-home-desktop-approved-v1.webp' in html
    assert 'hdvia-home-mobile-approved-v1.webp' in html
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
    assert 'href="/destinations"' in home
    assert 'action="/journey"' in home and 'name="q"' in home
    assert 'href="/register?role=partner"' in home
    for href in ('/journey', '/kinh-nghiem', '/profile', '/guide/apply', '/login'):
        assert 'href="'+href+'"' in home
    for retired in ('/tro-ly-ai', 'Thời tiết &amp; Cảnh báo', 'Điểm đến &amp; thông tin'):
        assert retired not in home
    journey = app.test_client().get("/journey").get_data(as_text=True)
    assert 'journey-layout hdvia-workspace-a' in journey
    assert '<aside class="side">' not in journey
    assert 'href="/kinh-nghiem"' in journey and 'href="/profile"' in journey
