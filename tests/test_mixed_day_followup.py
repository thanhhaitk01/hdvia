import pytest
from chat_context import operational_followup
from test_guide_followup import tour


def snapshot(date='2026-12-21', official=False):
    j=tour()
    j['weather_impact']=[{'day':2,'forecast_dates':[date],'action':'FORECAST_ACTION'}]
    if official:
        j['weather_impact'][0]['official_messages']=['OFFICIAL_ALERT']
        j['plan_b']=[{'day':2,'official_alerts':[{'source_url':'https://example.invalid/alert'}], 'action':'ALERT_ACTION','plan_c':'ALERT_PLAN_C'}]
    return j

@pytest.mark.parametrize('query,need_guide,need_service', [
    ('Ngày 2 thời tiết và tư liệu thuyết minh?',True,False),
    ('Ngày 2 thuyết minh và thời tiết?',True,False),
    ('Ngày 2 kiểm tra thời tiết và dịch vụ?',False,True),
    ('Ngày 2 thời tiết, dịch vụ và tư liệu thuyết minh?',True,True),
    ('Ngày 2 kiểm tra thời tiết?',False,False),
    ('Ngày 2 cần chuẩn bị gì nếu mưa?',False,False),
])
def test_mixed(query,need_guide,need_service):
    result=operational_followup(query,snapshot())
    assert result['intent']=='PLAN_B' and result['data_status']=='REFERENCE'
    assert ('GUIDE_FACT' in result['answer']) is need_guide
    assert ('SERVICE_TASK' in result['answer']) is need_service
    assert 'OTHER_DAY' not in result['answer']
    if 'nếu' not in query:
        assert 'FORECAST_ACTION' in result['answer']


def test_stale_forecast_mixed():
    result=operational_followup('Ngày 2 thời tiết và thuyết minh?',snapshot('2026-12-20'))
    assert 'FORECAST_ACTION' not in result['answer'] and 'GUIDE_FACT' in result['answer']
    assert 'Chưa có đánh giá thời tiết đúng ngày' in result['answer']


def test_official_mixed_retains_source():
    result=operational_followup('Ngày 2 cảnh báo và thuyết minh và dịch vụ?',snapshot(official=True))
    assert result['sources']==['https://example.invalid/alert']
    for token in ('OFFICIAL_ALERT','ALERT_ACTION','ALERT_PLAN_C','GUIDE_FACT','SERVICE_TASK'):
        assert token in result['answer']
    assert 'FORECAST_ACTION' not in result['answer']


def test_conditional_mixed():
    result=operational_followup('Ngày 2 nếu mưa thì sao, và tư liệu thuyết minh?',snapshot())
    assert 'tình huống giả định' in result['answer'] and 'GUIDE_FACT' in result['answer']
    assert 'FORECAST_ACTION' not in result['answer']
