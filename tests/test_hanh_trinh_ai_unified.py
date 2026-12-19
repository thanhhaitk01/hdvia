from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from unified_destination_search import unified_search

def test_hanh_trinh_ai_module_replaces_destination_nav():
    html=(ROOT/'templates/base.html').read_text(encoding='utf8')
    from qa.workspace_layout_fixture import app
    rendered = app.test_client().get("/journey").get_data(as_text=True)
    assert 'Trợ lý Hướng dẫn viên' in rendered
    navigation = rendered.split('aria-label="Điều hướng chính"', 1)[1].split('</nav>', 1)[0]
    assert 'href="/tro-ly-huong-dan-vien"' in navigation
    for retired in ('/tac-nghiep', '/kham-pha', '/tro-ly-ai', '/quy-chuan'):
        assert f'href="{retired}"' not in navigation
    assert 'Điểm đến & thông tin' not in html

def test_unified_search_recognizes_hanoi_and_returns_destination_context():
    r=unified_search('Hà Nội')
    assert r['intent']=='PLACE'
    assert r['context']['provinces']
    assert any(d['name']=='Hà Nội' for d in r['context']['destinations'])

def test_unified_search_recognizes_landmark_as_related_place():
    r=unified_search('Lăng Khải Định')
    assert r['intent']=='PLACE'
    assert r['context']['primary_destination']['name']=='Huế'
    assert any('Lăng Khải Định' in h for h in r['context']['primary_destination'].get('highlights',[]))

def test_unified_search_recognizes_itinerary():
    r=unified_search('Đà Nẵng → Hội An → Huế 4 ngày')
    assert r['intent']=='ITINERARY'


def test_hanh_trinh_ai_is_single_input_module():
    html=(ROOT/'templates/journey.html').read_text(encoding='utf8')
    from qa.workspace_layout_fixture import app
    rendered = app.test_client().get("/journey").get_data(as_text=True)
    assert rendered.count('id="journey-chat-form"') == 1
    assert rendered.count('id="query"') == 1
    assert rendered.count('name="query"') == 1
    assert 'name="itinerary"' not in rendered
    assert 'id="workspace-itinerary-content"' in rendered
    assert 'id="workspace-knowledge-content"' in rendered
    assert 'name="query"' in html
    assert 'name="itinerary"' not in html
    assert 'NHẬP HÀNH TRÌNH' not in html

def test_hanh_trinh_ai_supports_both_intents_in_same_input():
    assert unified_search('Hà Nội')['intent']=='PLACE'
    assert unified_search('Đà Nẵng → Hội An → Huế 4 ngày')['intent']=='ITINERARY'
