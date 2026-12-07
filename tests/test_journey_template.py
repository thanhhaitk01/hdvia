from pathlib import Path
import json
from html.parser import HTMLParser
from flask import Flask, render_template
from journey_workspace_view import workspace_view

ROOT=Path(__file__).resolve().parents[1]
HTML=(ROOT/'templates/journey.html').read_text(encoding='utf-8')

class Page(HTMLParser):
    def __init__(self):
        super().__init__();self.ids=[];self.links=[];self.forms=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if 'id' in attrs:self.ids.append(attrs['id'])
        if tag=='a' and 'href' in attrs:self.links.append(attrs['href'])
        if tag=='form':self.forms.append(attrs)

def render(result=None):
    app=Flask(__name__,template_folder=str(ROOT/'templates'),static_folder=str(ROOT/'static'))
    with app.test_request_context('/journey'):
        app.secret_key='test-only'
        return render_template('journey.html',user={'name':'QA','role':'GUIDE'},version='test',csrf_token='test-csrf',result=result,workspace_data=workspace_view(result,3),journey_error=None)

def test_journey_template_renders_vietnamese_result_sections():
    html=render()
    for phrase in ['Thời tiết 7 ngày','Cảnh báo','Thuyết minh','Phương án dự phòng','Đánh giá kết quả','/api/v1/journey/feedback']:
        assert phrase.lower() in html.lower()

def test_journey_template_avoids_old_technical_labels():
    assert 'Tour Briefing cho HDV' not in HTML and 'Plan B theo ngày' not in HTML

def test_journey_analysis_tabs_are_clickable_and_target_sections():
    page=Page();page.feed(render())
    for target in ['journey-assistant','journey-itinerary','journey-map','journey-knowledge','journey-analysis','thoi-tiet','canh-bao','du-phong']:
        assert '#'+target in page.links and page.ids.count(target)==1
    assert len(page.ids)==len(set(page.ids))

def test_journey_template_does_not_render_raw_result_json():
    result={'answer':'Thông tin','days':[],'internal_trace':'HIDDEN_INTERNAL_TRACE','weather':{'Huế':[{'date':'2026-12-06','token':'HIDDEN_SECRET'}]}}
    html=render(result)
    payload=html.split('id="workspace-initial-data">',1)[1].split('</script>',1)[0]
    data=json.loads(payload)
    assert data['weather']['Huế']==[{'date':'2026-12-06'}]
    assert 'HIDDEN_INTERNAL_TRACE' not in html and 'HIDDEN_SECRET' not in html
    assert '{{result.weather}}' not in HTML and '{{result.risk_map}}' not in HTML

def test_journey_template_unifies_destination_and_briefing_without_separate_module():
    html=render({'answer':'Bài giới thiệu','destination_context':[{'name':'Huế','overview':'Di sản','history':'Lịch sử Huế'}]})
    assert 'Di sản' in html and 'Lịch sử Huế' in html
    assert 'workspace-knowledge-content' in html and 'destinations.html' not in HTML
    assert html.count('id="journey-chat-form"')==1

def test_journey_has_six_analysis_sections():
    page=Page();page.feed(render())
    for target in ['thoi-tiet','canh-bao','gio-song','lo-trinh','du-phong','kinh-nghiem-hdv']:
        assert page.ids.count(target)==1
