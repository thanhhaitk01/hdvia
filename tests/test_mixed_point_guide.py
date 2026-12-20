import pytest
from chat_context import operational_followup
from test_point_guide_followup import point_tour


def snapshot():
    j = point_tour()
    j['weather_impact'] = [{'day': 2, 'forecast_dates': ['2026-12-21'], 'action': 'FORECAST_ACTION'}]
    return j

@pytest.mark.parametrize('query,expected,excluded,additional', [
    ('Ngày 2 thuyết minh về Đại Nội và thời tiết?', 'DAI_NOI_FACT', 'THIEN_MU_FACT', 'FORECAST_ACTION'),
    ('Ngày 2 thời tiết và tư liệu tại Chùa Thiên Mụ?', 'THIEN_MU_FACT', 'DAI_NOI_FACT', 'FORECAST_ACTION'),
    ('Ngày 2 thuyết minh tại Đại Nội và dịch vụ?', 'DAI_NOI_FACT', 'THIEN_MU_FACT', 'SERVICE_TASK'),
    ('Ngày 2 lịch trình và thuyết minh về Cầu Trường Tiền?', 'Cầu Trường Tiền: Chưa có tư liệu đúng điểm.', 'DAI_NOI_FACT', 'Lịch trình trong hồ sơ đã lưu'),
    ('Ngày 2 thời tiết, thuyết minh về Đại Nội, dịch vụ?', 'DAI_NOI_FACT', 'THIEN_MU_FACT', 'SERVICE_TASK'),
    ('Ngày 2 thuyết minh về Đại Nội?', 'DAI_NOI_FACT', 'THIEN_MU_FACT', 'Tư liệu biên tập'),
])
def test_mixed_exact_point(query, expected, excluded, additional):
    answer = operational_followup(query, snapshot())['answer']
    assert expected in answer and excluded not in answer and additional in answer

@pytest.mark.parametrize('query', [
    'Ngày 2 thuyết minh về Đại Nội và thuyết minh tại Chùa Thiên Mụ và thời tiết?',
    'Ngày 2 thuyết minh và dịch vụ?',
    'Ngày 2 thuyết minh về Đại Nội và Chùa Thiên Mụ?',
    'Ngày 2 thuyết minh về Đại Nội và tư liệu thuyết minh?',
])
def test_multi_or_broad(query):
    answer = operational_followup(query, snapshot())['answer']
    assert 'DAI_NOI_FACT' in answer and 'THIEN_MU_FACT' in answer


def test_official_sources_retained():
    j = snapshot()
    j['weather_impact'][0]['official_messages'] = ['OFFICIAL_ALERT']
    j['plan_b'] = [{'day':2,'official_alerts':[{'source_url':'https://example.invalid/alert'}], 'action':'ALERT_ACTION','plan_c':'ALERT_PLAN_C'}]
    result = operational_followup('Ngày 2 cảnh báo và thuyết minh tại Đại Nội?', j)
    assert result['sources'] == ['https://example.invalid/alert']
    assert 'OFFICIAL_ALERT' in result['answer'] and 'DAI_NOI_FACT' in result['answer'] and 'THIEN_MU_FACT' not in result['answer']


def test_two_points_exclude_third():
    j = snapshot()
    j['operations']['days'][1]['guide_briefing']['sites'].append({'name':'Cầu Trường Tiền','topics':[{'topic':'Lịch sử','text':'BRIDGE_FACT'}]})
    answer = operational_followup('Ngày 2 thuyết minh về Đại Nội và Chùa Thiên Mụ và thời tiết?',j)['answer']
    assert 'DAI_NOI_FACT' in answer and 'THIEN_MU_FACT' in answer and 'BRIDGE_FACT' not in answer and 'FORECAST_ACTION' in answer
