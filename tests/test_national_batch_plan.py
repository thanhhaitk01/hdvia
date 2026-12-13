from copy import deepcopy
from collections import Counter
import pytest
from province_data import PROVINCES_CURRENT
from qa.national_gap_handoff import build_handoff
from qa.knowledge_coverage_diagnostic import FACETS
from qa.national_batch_plan import build, fingerprint


@pytest.fixture(scope='module')
def handoff():
    rows=[]
    for p in PROVINCES_CURRENT:
        for domain, template in FACETS.items():
            ok=domain=='GEOGRAPHY'
            rows.append({'province_code':str(p['code']),'province':p['name'],'domain':domain,
                         'query':template.format(name=p['name']),'contract_pass':ok,
                         'failures':[] if ok else ['knowledge_gap_declared']})
    return build_handoff({'publication_authorized':False,'rows':rows})


def review_pair(handoff):
    selected=handoff['plans'][:2]
    records=[]; receipts=[]
    for i,p in enumerate(selected):
        r={k:p[k] for k in ('task_id','question_id','entity_id','entity','topic_id')}
        r.update(knowledge_id=f'candidate:{i}',proposed_value='Synthetic test content only',
                 access='FULL_PAGE_REVIEWED',source_evidence=[{'url':'https://example.org/review','locator':f'paragraph {i}'}],
                 execution_authorized=False,publication_authorized=False,curator_approved_for_publication=False)
        records.append(r)
        receipts.append({'knowledge_id':r['knowledge_id'],'fingerprint':fingerprint(r),'entity':r['entity'],
                         'topic_id':r['topic_id'],'identity_matches':[r['entity_id']],
                         'state':'READY_FOR_CURATOR_REVIEW_ONLY','reasons':[],'publication_authorized':False})
    return {'records':records,'publication_authorized':False},{'records':receipts,'publication_authorized':False}


def flat(result):
    return [b for packet in result['packets'] for b in packet]


def test_no_task_lost_or_authorized(handoff):
    r=build(handoff,batch_size=7)
    batches=flat(r)
    assert r['task_count']==204 and len(batches)==102
    assert all(len(packet)<=7 for packet in r['packets'])
    assert Counter(t['task_id'] for b in batches for t in b['tasks'])==Counter(t['task_id'] for t in handoff['plans'])
    assert all(len(b['tasks'])==2 and not b['execution_authorized'] and not b['source_read_authorized'] and not b['publication_authorized'] for b in batches)
    assert r['external_calls']==0 and not r['publication_authorized']
    assert r==build(handoff,batch_size=7)


def test_reviewed_page_shared_but_facets_separate(handoff):
    c,p=review_pair(handoff);r=build(handoff,c,p)
    assert r['awaiting_curator_count']==2 and r['unresearched_task_count']==202
    assert r['search_group_count']==101
    assert len(r['source_review_groups'])==1
    assert len({x['topic_id'] for x in r['source_review_groups'][0]['claims']})==2
    assert len({x['locator'] for x in r['source_review_groups'][0]['claims']})==2
    assert not r['source_review_groups'][0]['publication_authorized']


def test_hold_keeps_task_outstanding(handoff):
    c,p=review_pair(handoff);p['records'][0]['state']='HOLD'
    r=build(handoff,c,p)
    assert r['awaiting_curator_count']==1 and r['unresearched_task_count']==203
    assert any(t['task_id']==c['records'][0]['task_id'] for b in flat(r) for t in b['tasks'])


@pytest.mark.parametrize('kind',['changed_value','changed_locator','wrong_entity','wrong_topic','approved','duplicate','orphan','missing_receipt','wrong_identity','bad_url'])
def test_reject_bad_candidate(handoff,kind):
    c,p=review_pair(handoff); r=c['records'][0]
    if kind=='changed_value': r['proposed_value']+=' changed'
    elif kind=='changed_locator':r['source_evidence'][0]['locator']='different'
    elif kind=='wrong_entity':r['entity_id']='adm:99'
    elif kind=='wrong_topic':r['topic_id']='topic:99'
    elif kind=='approved':r['publication_authorized']=True
    elif kind=='duplicate':c['records'].append(deepcopy(r))
    elif kind=='orphan':p['records'].append({**p['records'][0],'knowledge_id':'orphan'})
    elif kind=='missing_receipt':p['records'].pop(0)
    elif kind=='wrong_identity':p['records'][0]['identity_matches']=['adm:99']
    elif kind=='bad_url':r['source_evidence'][0]['url']='http://example.org/review';p['records'][0]['fingerprint']=fingerprint(r)
    with pytest.raises(ValueError):build(handoff,c,p)


@pytest.mark.parametrize('kind',['duplicate','wrong_name','wrong_task','wrong_count','approved','missing_scope'])
def test_reject_bad_handoff(handoff,kind):
    h=deepcopy(handoff)
    if kind=='duplicate':h['plans'].append(deepcopy(h['plans'][0]));h['task_count']+=1
    elif kind=='wrong_name':h['plans'][0]['entity']='Khác'
    elif kind=='wrong_task':h['plans'][0]['task_id']='r:bad'
    elif kind=='wrong_count':h['task_count']+=1
    elif kind=='approved':h['plans'][0]['source_read_authorized']=True
    elif kind=='missing_scope':
        row=h['plans'].pop(0);h['task_count']-=1;h['by_domain'][row['domain']]-=1
    with pytest.raises(ValueError):build(h)


@pytest.mark.parametrize('size',[0,51,True,1.5])
def test_invalid_budget(handoff,size):
    with pytest.raises(ValueError):build(handoff,batch_size=size)
