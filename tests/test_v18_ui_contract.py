from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def test_v18_branding_and_vietnamese_ui():
    base=(ROOT/'templates/base.html').read_text(encoding='utf8')
    home=(ROOT/'templates/home.html').read_text(encoding='utf8')
    assert 'Bạn Đồng Hành Du Lịch Việt Nam' in base
    assert 'hdvia-logo.png' in base
    assert 'Hành Trình AI' in base
    assert 'Điểm đến & thông tin' not in home
    # A guest signs in once without choosing a search mode.
    from flask import render_template
    from qa.workspace_layout_fixture import app
    with app.test_request_context("/"):
        rendered = render_template("home.html", user=None, version="fixture")
    assert "hdvia-path-card" not in rendered
    assert "Đăng nhập để trò chuyện" in rendered
    assert "?mode=" not in rendered
    assert 'href="/kho-nghe"' in rendered
    assert '<strong>HDVIA</strong>' in rendered and 'Bạn đồng hành du lịch Việt Nam' in rendered
    assert 'hdvia-logo-header-v1.webp' in base
    journey = app.test_client().get("/journey").get_data(as_text=True)
    assert 'Thời tiết' in journey and 'Cảnh báo' in journey
    assert 'href="/kho-nghe"' in journey

def test_knowledge_pages_exist():
    for name in ['knowledge.html','knowledge_write.html','knowledge_detail.html']:
        assert (ROOT/'templates'/name).exists()
    assert (ROOT/'static/assets/hdvia-logo.png').exists()
