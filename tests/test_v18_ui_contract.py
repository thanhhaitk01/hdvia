from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def test_v18_branding_and_vietnamese_ui():
    base=(ROOT/'templates/base.html').read_text(encoding='utf8')
    home=(ROOT/'templates/home.html').read_text(encoding='utf8')
    assert 'Bạn Đồng Hành Du Lịch Việt Nam' in base
    assert 'hdvia-logo.png' in base
    assert 'Hành Trình AI' in base
    assert 'Điểm đến & thông tin' not in home
    # The approved four-card homepage moves knowledge and analysis to
    # the header/workspace rather than duplicating them as extra home cards.
    from flask import render_template
    from qa.workspace_layout_fixture import app
    with app.test_request_context("/"):
        rendered = render_template("home.html", user=None, version="fixture")
    assert rendered.count('class="hdvia-path-card ') == 4
    for label in ('Khám Phá<br>Điểm Đến', 'Lập Hành Trình<br>Thông Minh',
                  'Phương Án<br>Tối Ưu', 'Kết Nối<br>Cùng Đối Tác'):
        assert label in rendered
    assert 'href="/kinh-nghiem"' in rendered
    assert 'hdvia-logo-header-v1.webp' in rendered
    journey = app.test_client().get("/journey").get_data(as_text=True)
    assert 'Thời tiết' in journey and 'Cảnh báo' in journey
    assert 'href="/kinh-nghiem"' in journey

def test_knowledge_pages_exist():
    for name in ['knowledge.html','knowledge_write.html','knowledge_detail.html']:
        assert (ROOT/'templates'/name).exists()
    assert (ROOT/'static/assets/hdvia-logo.png').exists()
