from copy import deepcopy
import pytest
from province_data import PROVINCES_CURRENT, province_location_reference
from knowledge_recognition import recognize
from conversation_engine import ConversationIntelligenceEngine
from knowledge_cognition import plan_query, synthesize
from selfqa_feedback_loop import offline
from qa.knowledge_coverage_diagnostic import FACETS
from qa.national_gap_handoff import build_handoff

@pytest.mark.parametrize('province', PROVINCES_CURRENT, ids=lambda p:p['code'])
def test_location_is_reference_only(province):
    q=province['name']+' nằm ở đâu?'
    with offline():
        r=ConversationIntelligenceEngine().answer(q,allow_inline_research=False)
    assert r['data_status']=='REFERENCE'
    assert r['places'][0]['entity_id']=='adm:'+str(province['code'])
    assert province['region'] in r['answer'] and 'POI' not in r['answer']
    assert not r['knowledge_evidence'] and not r['answer_scope_gaps']

@pytest.mark.parametrize('q',['Tỉnh Cao Bằng có POI lân cận nào?', 'Tỉnh Cao Bằng nằm ở đâu và có ranh giới thế nào?', 'Tỉnh Cao Bằng ở đâu năm 2020?', 'Hà Giang nằm ở đâu?', 'Tỉnh Cao Bằng và Tỉnh Lạng Sơn nằm ở đâu?'])
def test_location_shortcut_rejects_extra_scope(q):
    assert province_location_reference(q,recognize(q)) is None

def test_food_enumeration_and_serving_remain_separate(monkeypatch):
    q='Đặc sản tiêu biểu và cách thưởng thức các món đặc trưng ở Tỉnh Cao Bằng là gì?'
    p=plan_query(q,recognize(q),'FOOD')
    assert set(p['topics'])=={'topic:26','topic:26/serving'}
    monkeypatch.setattr('knowledge_cognition._typed_index',lambda:(set(),{}))
    r=synthesize(p)
    assert not r['cognition']['complete'] and r['data_status']=='UNKNOWN'

def report():
    rows=[]
    for p in PROVINCES_CURRENT:
        for domain,t in FACETS.items():
            ok=domain=='GEOGRAPHY'
            rows.append({'province_code':str(p['code']),'province':p['name'],'domain':domain,'query':t.format(name=p['name']),'contract_pass':ok,'failures':[] if ok else ['knowledge_gap_declared']})
    return {'publication_authorized':False,'rows':rows}

def test_handoff_is_complete_and_held():
    with offline():
        a=build_handoff(report()); b=build_handoff(report())
    assert a['questions_unresolved']==102 and a['task_count']==204 and a['province_count']==34
    assert {p['task_id'] for p in a['plans']}=={p['task_id'] for p in b['plans']}
    assert all(p['execution_authorized'] is False and p['publication_authorized'] is False and p['source_read_authorized'] is False and p['entity_id'].startswith('adm:') for p in a['plans'])

@pytest.mark.parametrize('kind',['duplicate','missing','wrong_name','approved','wrong_score'])
def test_handoff_rejects_tampered_scope(kind):
    r=report()
    if kind=='duplicate':r['rows'].append(deepcopy(r['rows'][0]))
    elif kind=='missing':r['rows'].pop()
    elif kind=='wrong_name':r['rows'][0]['province']='Khác'
    elif kind=='approved':r['publication_authorized']=True
    else:r['rows'][0]['failures']=['knowledge_gap_declared']
    with pytest.raises(ValueError):build_handoff(r)

def test_national_handoff_reuses_exact_missing_scope_not_alias():
    import hashlib
    import json
    r = report()
    row = next(x for x in r['rows'] if x['domain'] == 'FOOD')
    eid = 'adm:' + row['province_code']
    row['quality_feedback'] = {'publication_authorized': False,
        'missing_scopes': [{'entity_id': eid, 'topic_id': 'topic:26/serving',
                            'state': 'MISSING'}]}
    with offline():
        a = build_handoff(r)
    selected = [p for p in a['plans'] if p['entity_id'] == eid and p['domain'] == 'FOOD']
    assert a['task_count'] == 203 and len(selected) == 1
    p = selected[0]
    assert p['required_claim_scopes'] == [{'entity_id': eid, 'topic_id': 'topic:26/serving'}]
    canonical = json.dumps([eid, 'topic:26/serving'], ensure_ascii=False, separators=(',', ':'))
    assert p['national_scope_id'] == 'national:' + hashlib.sha256(canonical.encode()).hexdigest()[:24]
    assert not p['source_read_authorized'] and not p['execution_authorized'] and not p['publication_authorized']
    row['quality_feedback']['missing_scopes'][0]['entity_id'] = 'dst:other'
    with offline():
        b = build_handoff(r)
    assert b['task_count'] == 204
    assert all(p['entity_id'].startswith('adm:') for p in b['plans'])
