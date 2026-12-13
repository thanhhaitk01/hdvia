import pytest
from chat_context import operational_followup
from test_mixed_day_followup import snapshot

@pytest.mark.parametrize('query, schedule, guide, service, risk', [
    ('Ngày 2 lịch trình và thuyết minh?', True, True, False, False),
    ('Ngày 2 thuyết minh và lịch trình?', True, True, False, False),
    ('Ngày 2 khung giờ và dịch vụ?', True, False, True, False),
    ('Ngày 2 thời tiết và lịch trình?', True, False, False, True),
    ('Ngày 2 lịch trình, thời tiết, thuyết minh và dịch vụ?', True, True, True, True),
    ('Ngày 2 đi đâu và thuyết minh gì?', True, True, False, False),
    ('Ngày 2 kiểm tra lịch trình?', True, False, False, False),
    ('Ngày 2 thuyết minh theo lịch trình?', False, True, False, False),
    ('Ngày 2 thời tiết theo khung giờ?', False, False, False, True),
    ('Ngày 2 dịch vụ theo chương trình?', False, False, True, False),
])
def test_schedule_scope(query, schedule, guide, service, risk):
    result = operational_followup(query, snapshot())
    answer = result['answer']
    for token, wanted in [('SCHEDULE_FACT',schedule),('GUIDE_FACT',guide),('SERVICE_TASK',service),('FORECAST_ACTION',risk)]:
        assert (token in answer) == wanted
    assert 'OTHER_DAY' not in answer
    assert result['intent'] == ('PLAN_B' if risk else 'ITINERARY')

def test_schedule_official_sources_preserved():
    result = operational_followup('Ngày 2 lịch trình và cảnh báo?', snapshot(official=True))
    assert 'SCHEDULE_FACT' in result['answer'] and 'OFFICIAL_ALERT' in result['answer']
    assert result['sources'] == ['https://example.invalid/alert'] and result['data_status'] == 'REFERENCE'

def test_missing_schedule_explicit():
    j = snapshot()
    j['operations']['days'][1].pop('source_text')
    result = operational_followup('Ngày 2 lịch trình và thuyết minh?', j)
    assert 'Chưa có nội dung' in result['answer'] and 'GUIDE_FACT' in result['answer']
