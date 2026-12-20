from copy import deepcopy
from tour_briefing import attach_tour_briefing, day_operational_guidance
from journey_operations import guide_decision_answer
import pytest


def fixture(weather, plans=()):
    day = {'day': 1, 'date': '2027-01-01', 'places': ['Huế'],
           'operational_profile': {'alternatives': [{'plan_b': 'NORMAL_B', 'plan_c': 'NORMAL_C'}]}}
    return {'operations': {'kind': 'SUPPLIED_TOUR', 'days': [day], 'start_date': '2027-01-01'},
            'weather_impact': weather, 'plan_b': list(plans)}, day


@pytest.mark.parametrize('messages,alerts', [(['ALERT'], []), ([], [{'id':'alert'}])])
@pytest.mark.parametrize('has_backup', [True,False])
def test_official_alert_no_routine_option(messages, alerts, has_backup):
    plans = [{'day':1,'official_alerts':[{'id':'alert'}],'action':'ALERT_B','plan_c':'ALERT_C'}] if has_backup else []
    r,d=fixture([{'day':1,'official_messages':messages,'official_alerts':alerts}], plans)
    g=day_operational_guidance(r,d)
    attach_tour_briefing(r,{})
    answer=guide_decision_answer(r)
    assert g['official'] and all(x in answer for x in g['official'])
    assert g['backups']==d['guide_briefing']['handoff']['conditional_backup']
    assert all(x in answer for x in g['backups'])
    assert 'NORMAL_B' not in answer


@pytest.mark.parametrize('rows', [[], [{'day':1,'forecast_dates':['2027-01-02'],'action':'WRONG_DATE'}],
    [{'day':1,'forecast_dates':['2027-01-01'],'forecast_missing_places':['Huế'],'level':'LOW','action':'ALL_CLEAR'}],
    [{'day':1,'forecast_dates':['2027-01-01','2027-01-02'],'action':'MIXED'}],
    [{'day':1,'forecast_dates':['2027-01-01'],'level':'UNKNOWN','action':'UNKNOWN'}]])
def test_missing_or_partial_forecast_never_claims_complete(rows):
    r,d=fixture(rows); original=deepcopy(r)
    g=day_operational_guidance(r,d)
    assert not g['complete'] and not g['actions'] and r==original
    answer=guide_decision_answer(r)
    assert 'chưa đủ dự báo' in answer
    assert not any(x in answer for x in ['WRONG_DATE','ALL_CLEAR','MIXED','UNKNOWN'])


@pytest.mark.parametrize('level',['HIGH','MEDIUM'])
def test_risk_preempts_routine_alternatives(level):
    r,d=fixture([{'day':1,'forecast_dates':['2027-01-01'],'level':level,'action':'RISK_ACTION'}])
    g=day_operational_guidance(r,d); attach_tour_briefing(r,{})
    answer=guide_decision_answer(r)
    assert g['review'] and 'RISK_ACTION' in answer and 'NORMAL_B' not in answer
    assert g['backups']==d['guide_briefing']['handoff']['conditional_backup']
    assert all(x in answer for x in g['backups'])


def test_other_day_alert_does_not_change_today_and_complete_forecast_retained():
    r,d=fixture([{'day':2,'official_messages':['OTHER_DAY']}, {'day':1,'forecast_dates':['2027-01-01'],'level':'LOW','action':'TODAY_ACTION'}])
    g=day_operational_guidance(r,d); answer=guide_decision_answer(r)
    assert g['complete'] and not g['official'] and not g['review']
    assert 'OTHER_DAY' not in answer and 'TODAY_ACTION' in answer and 'NORMAL_B' in answer


def test_shared_forecast_fallback_keeps_exact_days_and_separate_alerts():
    rows = [{"day": 1, "level": "UNKNOWN"}, {"day": 2, "level": "UNKNOWN"},
            {"day": 3, "official_messages": ["CẢNH BÁO QA NGÀY 3"]}]
    result, day = fixture(rows)
    result["operations"]["days"] = [day, {**day, "day": 2}, {**day, "day": 3}]
    answer = guide_decision_answer(result)
    assert "Dự phòng khi chưa đủ dự báo (ngày 1, 2)" in answer
    assert answer.count("Xác nhận điều kiện thực tế và dịch vụ trước khi thực hiện.") == 1
    assert answer.count("CẢNH BÁO QA NGÀY 3") == 1


def test_saved_followup_does_not_hide_official_alert_without_matching_plan():
    from chat_context import operational_followup
    r,d=fixture([{'day':1,'official_alerts':[{'id':'A'}]}])
    d['operational_profile']['alternatives'][0]['trigger']='NORMAL'
    answer=operational_followup('Ngày 1 thời tiết thế nào?',r)['answer']
    assert 'cảnh báo chính thức' in answer and 'NORMAL_B' not in answer


def test_saved_followup_partial_low_forecast_not_used():
    from chat_context import operational_followup
    r,d=fixture([{'day':1,'forecast_dates':['2027-01-01'],'forecast_missing_places':['Huế'],'level':'LOW','action':'ALL_CLEAR'}])
    d['operational_profile']['alternatives'][0]['trigger']='NORMAL'
    answer=operational_followup('Ngày 1 thời tiết thế nào?',r)['answer']
    assert 'ALL_CLEAR' not in answer and 'Chưa có đánh giá thời tiết đúng ngày' in answer


def test_saved_followup_risk_preempts_routine_options():
    from chat_context import operational_followup
    r,d=fixture([{'day':1,'forecast_dates':['2027-01-01'],'level':'HIGH','action':'RISK_ACTION'}])
    d['operational_profile']['alternatives'][0]['trigger']='NORMAL'
    answer=operational_followup('Ngày 1 thời tiết thế nào?',r)['answer']
    assert 'RISK_ACTION' in answer and 'NORMAL_B' not in answer
