from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def test_v18_branding_and_vietnamese_ui():
    base=(ROOT/'templates/base.html').read_text(encoding='utf8')
    home=(ROOT/'templates/home.html').read_text(encoding='utf8')
    assert 'Bạn Đồng Hành Du Lịch Việt Nam' in base
    assert 'hdvia-logo.png' in base
    assert 'Hành Trình AI' in base
    assert 'Điểm đến & thông tin' not in home
    # Keep the four entrances and let the assistant own their workflows.
    from flask import render_template
    from qa.workspace_layout_fixture import app
    with app.test_request_context("/"):
        rendered = render_template("home.html", user=None, version="fixture")
    assert rendered.count('class="hdvia-path-card ') == 4
    for label in ('Hành trình AI', 'Hỏi AI HDVIA', 'Tra cứu điểm đến', 'Kho kinh nghiệm HDV'):
        assert label in rendered
    for mode in ('journey', 'ask', 'discover'):
        assert f'href="/tro-ly-huong-dan-vien?mode={mode}"' in rendered
    assert 'href="/kho-nghe"' in rendered
    assert 'hdvia-logo-header-v1.webp' in rendered
    journey = app.test_client().get("/journey").get_data(as_text=True)
    assert 'Thời tiết' in journey and 'Cảnh báo' in journey
    assert 'href="/kho-nghe"' in journey

def test_knowledge_pages_exist():
    for name in ['knowledge.html','knowledge_write.html','knowledge_detail.html']:
        assert (ROOT/'templates'/name).exists()
    assert (ROOT/'static/assets/hdvia-logo.png').exists()
