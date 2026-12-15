import importlib.util
from pathlib import Path
from copy import deepcopy
import pytest
from unittest.mock import Mock
from apply_preview_handoff import updated_source, ANCHOR, REPORT
# Load explicit path to avoid collision with the repository's qa package in tests.
spec=importlib.util.spec_from_file_location('learning_handoff',Path(__file__).parents[1]/'qa/unified_learning_handoff.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
SHA='a'*40

def fixture():
    t={'task_id':'p','entity_id':'dst:hue','topic_id':'topic:10','domain':'HISTORY','question':'Lịch sử Huế?'}
    child={**t,'task_id':'c','parent_task_id':'p','publication_policy':'REVIEW_REQUIRED','publication_authorized':False}
    result={'ok':True,'promoted_claims':0,'verified_claims':0,'executed_tasks':1,'durably_queued_followups':1,'next_research_tasks':1,'next_tasks':[child]}
    store=Mock(); store.current.return_value={'task_key':m._key('c'),'revision':1,'payload':deepcopy(child)}
    completion=Mock();completion.pending_quality_review.return_value=None
    return t,result,store,completion

def run(t,r,s,c,prior=None): return m.handoff([t],r,s,c,sha=SHA,prior=prior)

def test_handoff():
    t,r,s,c=fixture();x=run(t,r,s,c);assert x['followup_receipts'][0]['revision']==1 and x['publication_authorized'] is False and x['actual_answer_retests']==0

@pytest.mark.parametrize('field,value',[('ok',False),('promoted_claims',1),('verified_claims',True),('executed_tasks',2),('durably_queued_followups',0),('next_research_tasks',0)])
def test_invalid_counts(field,value):
    t,r,s,c=fixture();r[field]=value
    with pytest.raises(ValueError):run(t,r,s,c)

@pytest.mark.parametrize('field,value',[('entity_id','dst:ha-noi'),('topic_id','topic:20'),('parent_task_id','other'),('publication_authorized',True),('publication_policy','AUTO'),('source_read_authorized',True)])
def test_checkpoint_scope_or_grant(field,value):
    t,r,s,c=fixture();s.current.return_value['payload'][field]=value
    with pytest.raises(ValueError):run(t,r,s,c)

def test_no_checkpoint():
    t,r,s,c=fixture();s.current.return_value=None
    with pytest.raises(ValueError):run(t,r,s,c)

def test_unrelated_child():
    t,r,s,c=fixture();r['next_tasks'][0]['parent_task_id']='other'
    with pytest.raises(ValueError):run(t,r,s,c)

def pending(t):
    return {**t,'completion_id':'complete-p','record_id':'r1','next_action':'RETEST_EXACT_PUBLISHED_ANSWER','review_only':True,'execution_authorized':False,'source_read_authorized':False,'publication_authorized':False,'quality_gap_closed':False}

def test_pending_and_recheck():
    t,r,s,c=fixture();c.pending_quality_review.return_value=pending(t)
    x=run(t,r,s,c);assert x['unresolved_reviews']==1 and x['pending_reviews'][0]['record_id']=='r1'
    c.pending_quality_review.return_value={**pending(t),'record_id':'r2'}
    y=run(t,r,s,c,prior=x);assert y['pending_reviews'][0]['record_id']=='r2'

def test_missing_current_review_preserved():
    t,r,s,c=fixture();c.pending_quality_review.return_value=pending(t)
    x=run(t,r,s,c);c.pending_quality_review.return_value=None
    y=run(t,r,s,c,prior=x);assert y['unresolved_reviews']==1 and y['pending_reviews']==[]

def test_no_review_grant():
    t,r,s,c=fixture();c.pending_quality_review.return_value={**pending(t),'source_read_authorized':True}
    with pytest.raises(ValueError):run(t,r,s,c)

def test_prior_identity_conflict():
    t,r,s,c=fixture();c.pending_quality_review.return_value=pending(t);x=run(t,r,s,c)
    x['review_identities'][0]['topic_id']='topic:20'
    with pytest.raises(ValueError):run(t,r,s,c,prior=x)

def test_empty_cycle():
    assert m.handoff([],{},Mock(),Mock(),sha=SHA)['followup_receipts']==[]

def test_exact_28_inventory():
    routes={f'{i:02}':('route','event','scope') for i in range(1,29)}
    assert len(m.process_inventory(routes))==28
    routes.pop('28')
    with pytest.raises(ValueError):m.process_inventory(routes)

def test_patch_anchors():
    text=ANCHOR+REPORT;new=updated_source(text);assert 'learning_handoff=handoff' in new and 'process_inventory(ROUTES)' in new
    with pytest.raises(ValueError):updated_source(new)

def test_prior_revision_mismatch():
    t,r,s,c=fixture()
    with pytest.raises(ValueError):run(t,r,s,c,prior={'target_sha':'b'*40})

def test_review_scope_mismatch():
    t,r,s,c=fixture();c.pending_quality_review.return_value={**pending(t),'required_claim_scopes':[{'entity_id':'dst:other'}]}
    with pytest.raises(ValueError):run(t,r,s,c)

@pytest.mark.parametrize('field,value',[('identity_resolution_status','OTHER'),('curator_approved_for_publication',True),('entity','Sai đối tượng'),('place','Sai địa điểm')])
def test_child_completion_identity_fields(field,value):
    t,r,s,c=fixture();s.current.return_value['payload'][field]=value
    with pytest.raises(ValueError):run(t,r,s,c)

def test_retain_completion_identity_fields():
    t,r,s,c=fixture();t.update(identity_resolution_status='REVIEWED',curator_approved_for_publication=False,entity='Huế',place='Huế')
    c.pending_quality_review.return_value=pending(t)
    x=run(t,r,s,c)
    for key in ('identity_resolution_status','curator_approved_for_publication','entity','place'):
        assert x['review_identities'][0][key]==t[key]
