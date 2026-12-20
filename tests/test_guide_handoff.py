from copy import deepcopy
import os
from unittest.mock import patch
from tour_briefing import attach_tour_briefing
from knowledge_cognition import plan_query
from knowledge_recognition import recognize


def fixture():
    return {'operations':{'kind':'SUPPLIED_TOUR','issues':[{'day':1,'severity':'HIGH','message':'A1'},{'day':2,'severity':'HIGH','message':'A2'},{'day':None,'severity':'HIGH','message':'ALL'}], 'days':[
        {'day':1,'date':'2027-01-01','places':['Huế'],'operational_profile':{'services':[{'optional':True,'task':'S1'}],'alternatives':[{'plan_b':'B1','plan_c':'C1'}]}},
        {'day':2,'date':'2027-01-02','places':['Hội An'],'operational_profile':{'services':[{'task':'S2'}],'alternatives':[{'plan_b':'B2','plan_c':'C2'}]}}]},
        'pre_tour_brief':{'guest_requirements':[{'task':'REST','status':'NEEDS_CONFIRMATION'}], 'guest_pace_review':[{'day':1,'task':'PACE1'}]},
        'weather_impact':[{'day':1,'forecast_dates':['2027-01-02'],'official_messages':['ALERT1']},{'day':2,'forecast_dates':['2027-01-02'],'forecast_missing_places':['Hội An']}],
        'plan_b':[{'day':1,'official_alerts':[{'id':'test'}],'action':'OFFICIAL_B','plan_c':'OFFICIAL_C'}]}


def test_handoff_day_scope_and_official_priority():
    r=fixture();original=deepcopy(r)
    attach_tour_briefing(r, {})
    a,b=[d['guide_briefing']['handoff'] for d in r['operations']['days']]
    assert a['priority_checks']==['ALERT1','A1','ALL']
    assert b['priority_checks']==['A2','ALL']
    assert 'REST' in a['before'] and 'REST' in b['before']
    assert 'PACE1' in a['before'] and 'PACE1' not in b['before']
    assert 'Dịch vụ tùy chọn — S1' in a['before'] and 'S2' in b['before']
    assert a['conditional_backup']==['OFFICIAL_B','OFFICIAL_C']
    assert b['conditional_backup']==['B2','C2']
    assert all(any('dự báo đúng ngày' in s for s in x['before']) for x in [a,b])
    assert all(x['status']=='REVIEW_REQUIRED' for x in [a,b])
    for d in r['operations']['days']: del d['guide_briefing']
    assert r==original


def test_handoff_unmatched_official_backup_is_not_normal_alternative():
    r=fixture();r['plan_b']=[]
    attach_tour_briefing(r,{})
    b=r['operations']['days'][0]['guide_briefing']['handoff']['conditional_backup']
    assert len(b)==1 and 'cảnh báo' in b[0]


def test_food_compound_and_comparison_exclusion():
    q='Bún bò Huế bắt nguồn từ đâu và thường có những thành phần gì? Có biết chính xác năm ra đời không?'
    p=plan_query(q,recognize(q),'FOOD')
    assert set(p['topics'])=={'topic:26/origin','topic:26/ingredients'}
    q='So sánh vai trò lịch sử của Hội An và Mỹ Sơn, không so sánh kiến trúc.'
    p=plan_query(q,recognize(q),'ARCHITECTURE')
    assert p['topics']==['topic:09'] and p['excluded_topics']==['topic:27']


def test_actual_conversation_compound_and_exclusion():
    from conversation_engine import ConversationIntelligenceEngine
    from selfqa_feedback_loop import offline
    from qa.knowledge_coverage_diagnostic import FLAGS
    with offline(),patch.dict(os.environ,FLAGS):
        engine=ConversationIntelligenceEngine()
        a=engine.answer('Bún bò Huế bắt nguồn từ đâu và thường có những thành phần gì? Có biết chính xác năm ra đời không?',allow_inline_research=False)['answer']
        b=engine.answer('So sánh vai trò lịch sử của Hội An và Mỹ Sơn, không so sánh kiến trúc.',allow_inline_research=False)['answer']
    assert 'Thuận Hóa' in a and 'sả' in a and 'không xác định năm' in a
    assert 'Chăm Pa' in b and 'thương cảng' in b and 'Kiến trúc:' not in b
