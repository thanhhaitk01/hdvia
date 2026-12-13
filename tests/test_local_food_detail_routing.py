from knowledge_recognition import recognize
from knowledge_cognition import plan_query, synthesize
import pytest

@pytest.mark.parametrize('place', ['Đà Nẵng','Hội An','Huế','Hà Nội','Hạ Long','Đà Lạt','Thành phố Hồ Chí Minh','Quảng Ngãi'])
def test_origin_and_serving_require_independent_evidence(place):
    query=f'Nguồn gốc và cách thưởng thức các món đặc trưng tại {place} như thế nào?'
    plan=plan_query(query, recognize(query), 'FOOD')
    assert set(plan['topics'])=={'topic:26/origin','topic:26/serving'}
    assert all(j['strict'] for j in plan['jobs'])
    assert len({j['entity']['entity_id'] for j in plan['jobs']})==1

def test_no_overview_or_unverified_claim_as_substitute(monkeypatch):
    query='Nguồn gốc và cách thưởng thức các món đặc trưng tại Đà Nẵng như thế nào?'
    plan=plan_query(query, recognize(query), 'FOOD')
    monkeypatch.setattr('knowledge_cognition._typed_index', lambda: (set(), {}))
    result=synthesize(plan)
    assert not result['cognition']['complete']
    assert result['data_status']=='UNKNOWN'
    assert all(x['status']=='MISSING' for x in result['cognition']['coverage'])

def test_named_food_and_operational_routes_are_preserved():
    query='Bún bò Huế có nguồn gốc từ đâu?'
    plan=plan_query(query, recognize(query), 'FOOD')
    assert plan['topics']==['topic:26/origin']
    assert plan['jobs'][0]['entity']['entity_id']=='food:bun-bo-hue'
    query='Thời tiết Đà Nẵng hôm nay'
    assert plan_query(query,recognize(query),'WEATHER') is None

@pytest.mark.parametrize('query,facet', [('Nguồn gốc món đặc trưng tại Đà Nẵng?', 'topic:26/origin'),('Cách thưởng thức món đặc trưng tại Đà Nẵng?', 'topic:26/serving')])
def test_single_requested_detail(query,facet,monkeypatch):
    monkeypatch.setattr('knowledge_cognition._typed_index',lambda:(set(),{}))
    plan=plan_query(query,recognize(query),'FOOD')
    assert plan['topics']==[facet]
    assert plan['jobs'][0]['strict']

def test_research_handoff_can_find_serving_claims():
    from selfqa_research_queue import TOPICS
    assert 'topic:26/serving' in TOPICS['FOOD']
