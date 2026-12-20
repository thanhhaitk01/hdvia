import pytest
from chat_context import operational_followup


def tour(sites=None):
    if sites is None:
        sites=[{"name":"Đại Nội", "topics":[{"topic":"Lịch sử", "text":"GUIDE_FACT"}]}]
    return {"operations":{"kind":"SUPPLIED_TOUR", "days":[
        {"day":1,"date":"2026-12-20","guide_briefing":{"sites":[{"name":"Điểm khác","topics":[{"topic":"Lịch sử","text":"OTHER_DAY"}]}]}},
        {"day":2,"date":"2026-12-21","source_text":"SCHEDULE_FACT", "guide_briefing":{"sites":sites},
         "operational_profile":{"services":[{"category":"Vé","task":"SERVICE_TASK"}]}}],
         "issues":[{"day":2,"message":"SERVICE_ISSUE"}]}}

@pytest.mark.parametrize('query', ['Ngày 2 cần chuẩn bị tư liệu thuyết minh gì?', 'Ngày 2 kiểm tra tư liệu thuyết minh', 'Ngày 2 xác nhận tư liệu thuyết minh', 'Ngày 2 thuyết minh gì?'])
def test_guide_only(query):
    answer=operational_followup(query,tour())['answer']
    assert 'GUIDE_FACT' in answer and 'SERVICE_TASK' not in answer and 'OTHER_DAY' not in answer

@pytest.mark.parametrize('query',['Ngày 2 cần chuẩn bị dịch vụ và tư liệu thuyết minh gì?', 'Ngày 2 thuyết minh và tác nghiệp'])
def test_both(query):
    answer=operational_followup(query,tour())['answer']
    assert 'GUIDE_FACT' in answer and 'SERVICE_TASK' in answer and 'SERVICE_ISSUE' in answer

@pytest.mark.parametrize('query',['Ngày 2 cần chuẩn bị gì?', 'Ngày 2 kiểm tra dịch vụ gì?'])
def test_service_only(query):
    answer=operational_followup(query,tour())['answer']
    assert 'SERVICE_TASK' in answer and 'GUIDE_FACT' not in answer

def test_missing_and_malformed_topics():
    sites=[None, {}, {"name":"Đại Nội", "topics":[None,{}, {"topic":"Lịch sử","text":""}]}]
    answer=operational_followup('Ngày 2 thuyết minh gì?',tour(sites))['answer']
    assert 'Đại Nội: Chưa có tư liệu đúng điểm.' in answer

def test_duplicate_topics():
    topic={"topic":"Lịch sử","text":"GUIDE_FACT"}
    answer=operational_followup('Ngày 2 tư liệu',tour([{"name":"Đại Nội","topics":[topic,topic]}]))['answer']
    assert answer.count('GUIDE_FACT')==1

def test_schedule_only():
    assert 'SCHEDULE_FACT' in operational_followup('Ngày 2 lịch trình',tour())['answer']

def test_risk_still_takes_priority():
    result=operational_followup('Ngày 2 nếu mưa thì sao?',tour())
    assert result['intent']=='PLAN_B' and 'tình huống giả định' in result['answer']
