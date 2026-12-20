import pytest
from planning_engine import PlanningEngine
from decision_engine import DecisionEngine

@pytest.mark.parametrize('weather', [{}, {'days': 1}, {'max_rain_probability': 0}, {'max_rain_probability': True,'max_wind_kmh':0}, {'max_rain_probability':float('nan'),'max_wind_kmh':10}, {'max_rain_probability':101,'max_wind_kmh':0}, {'max_rain_probability':0,'max_wind_kmh':-1}])
def test_missing_or_invalid_weather_not_clearance(weather):
    p=PlanningEngine().plan('Dự báo thời tiết ngày 2',weather=weather)
    assert p['decision']=='CHECK' and not p['safety_confirmed']
    assert DecisionEngine().decide(confidence=.9,risks=p['risks'])['action']=='RESEARCH'

def test_zero_valid_not_missing_but_not_safety_clearance():
    p=PlanningEngine().plan('Thời tiết',weather={'max_rain_probability':0,'max_wind_kmh':0})
    assert p['decision']=='KEEP' and not p['safety_confirmed']
    assert not p['risks']

def test_nonweather_question_no_spurious_gap():
    p=PlanningEngine().plan('Lịch sử Huế')
    assert not p['risks'] and not p['safety_confirmed']
    assert not p['alternatives']

@pytest.mark.parametrize('conflicts,gaps,confidence',[(1,2,.1),(0,3,.9),(0,0,.9)])
def test_severe_safety_first(conflicts,gaps,confidence):
    p=PlanningEngine().plan('Thời tiết',weather={'severe_weather_codes':[95]})
    d=DecisionEngine().decide(confidence=confidence,conflicts=conflicts,critical_gaps=gaps,risks=p['risks'])
    assert d['action']=='SAFETY_FIRST' and d['conflicts']==conflicts and d['critical_gaps']==gaps

@pytest.mark.parametrize('confidence',[float('nan'),float('inf'),True,-1,2,None])
def test_invalid_confidence_never_answer(confidence):
    assert DecisionEngine().decide(confidence=confidence)['action']=='RESEARCH'

def test_guest_constraints_and_tradeoffs():
    p=PlanningEngine().plan('Nếu mưa thì đổi thứ tự',weather={'max_rain_probability':80,'max_wind_kmh':10},constraints={'guest_profile':{'elderly':True,'mobility_limit':True},'guide_objectives':['backup']})
    assert p['decision']=='ADJUST'
    assert {x['option'] for x in p['alternatives']}=={'INDOOR','RESCHEDULE','DEFER'}
    assert all(x['condition'] and x['tradeoff'] and any('lối tiếp cận' in c for c in x['checks']) for x in p['alternatives'])
    assert DecisionEngine().decide(confidence=.8,risks=p['risks'])['action']=='ADJUST_PLAN'

def test_no_stereotype_from_nationality():
    p=PlanningEngine().plan('Đề xuất',constraints={'guest_profile':{'international':True},'guide_objectives':['optimize']})
    assert p['alternatives'] and all(len(x['checks'])==1 for x in p['alternatives'])

def test_conflict_priority_when_no_severe():
    assert DecisionEngine().decide(confidence=.9,conflicts=1)['action']=='VERIFY'
