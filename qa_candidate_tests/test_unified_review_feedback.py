import importlib.util
from pathlib import Path
from contextlib import nullcontext
from unittest.mock import Mock
from copy import deepcopy
import pytest
spec=importlib.util.spec_from_file_location('unified_review_feedback',Path(__file__).parents[1]/'qa/unified_review_feedback.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
SHA='a'*40
ENV={'VERCEL_ENV':'qa','GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'thanhhaitk01/hdvia','GITHUB_REF':'refs/heads/qa/issue-59-release-gate','GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_SHA':SHA,'HDVIA_UNIFIED_PREVIEW_SHA':SHA,'HDVIA_KNOWLEDGE_LEDGER_BACKEND':'postgres','HDVIA_TASK_CHECKPOINT_BACKEND':'postgres','HDVIA_AUTOMATION_STOP':'0'}

def fixture(n=1):
    identities=[{'task_id':f't{i:02}','entity_id':'dst:hue','topic_id':'topic:10','question':'Lịch sử Huế?','domain':'HISTORY'} for i in range(n)]
    handoff={'target_sha':SHA,'publication_authorized':False,'review_identities':identities}
    def row(t):return {**t,'completion_id':'c-'+t['task_id'],'record_id':'r1','next_action':'RETEST_EXACT_PUBLISHED_ANSWER','review_only':True,'execution_authorized':False,'source_read_authorized':False,'publication_authorized':False,'quality_gap_closed':False}
    completion=Mock();completion.pending_quality_review.side_effect=row
    def retest(r,engine,lookup):return {k:r[k] for k in ('task_id','completion_id','record_id')}|{'state':'TRACEABLE_ACTUAL_ANSWER_EDITORIAL_REVIEW_REQUIRED','actual_answer_retested':True,'quality_gap_closed':False,'publication_authorized':False}
    return handoff,completion,Mock(side_effect=retest)

def run(h,c,r,rotation=0):return m.review_handoff(h,c,None,lookup=Mock(),sha=SHA,rotation=rotation,retest=r,offline=nullcontext)

def test_positive_review_is_not_publication():
    h,c,r=fixture();x=run(h,c,r);assert x['actual_answer_retests']==1 and x['quality_gaps_closed']==0 and x['rows'][0]['execution_authorized'] is False

def test_rotation_includes_held():
    h,c,r=fixture(9);a=run(h,c,r);b=run(h,c,r,a['rotation']);assert len(a['rows'])==len(b['rows'])==6 and len({x['task_id'] for x in a['rows']+b['rows']})==9

def test_missing_completion_held():
    h,c,r=fixture();c.pending_quality_review.side_effect=None;c.pending_quality_review.return_value=None;assert run(h,c,r)['rows'][0]['state']=='HOLD_MISSING_CURRENT_COMPLETION';r.assert_not_called()

def test_research_hold_not_retested():
    h,c,r=fixture();orig=c.pending_quality_review.side_effect;c.pending_quality_review.side_effect=lambda t:{**orig(t),'next_action':'REVIEW_MISSING_EVIDENCE'};assert run(h,c,r)['rows'][0]['state']=='HOLD_RESEARCH_OR_EDITORIAL_REVIEW';r.assert_not_called()

@pytest.mark.parametrize('field,value',[('entity_id','dst:other'),('topic_id','topic:20'),('execution_authorized',True),('source_read_authorized',True),('publication_authorized',True),('quality_gap_closed',True)])
def test_reject_scope_or_grant(field,value):
    h,c,r=fixture();orig=c.pending_quality_review.side_effect;c.pending_quality_review.side_effect=lambda t:{**orig(t),field:value}
    with pytest.raises(ValueError):run(h,c,r)
    r.assert_not_called()

def test_changed_completion_during_answer():
    h,c,r=fixture();a=c.pending_quality_review.side_effect(h['review_identities'][0]);c.pending_quality_review.side_effect=[a,{**a,'record_id':'r2'}];assert run(h,c,r)['rows'][0]['state']=='HOLD_COMPLETION_CHANGED_DURING_RETEST'

@pytest.mark.parametrize('field,value',[('task_id','wrong'),('quality_gap_closed',True),('publication_authorized',True),('actual_answer_retested',1)])
def test_bad_retest_receipt(field,value):
    h,c,r=fixture();orig=r.side_effect;r.side_effect=lambda *a,**kw:{**orig(*a,**kw),field:value}
    with pytest.raises(ValueError):run(h,c,r)

def setup_store(h):
    cp={'task_key':m.HANDOFF_KEY,'revision':1,'payload':{'target_sha':SHA,'learning_handoff':h}}
    s=Mock();s.catalog_execution_guard.return_value=nullcontext(True);s.current.side_effect=lambda key:deepcopy(cp) if key==m.HANDOFF_KEY else None;s.append.return_value='COMMITTED';return s

def cycle(h,c,r,s,env=ENV):return m.run_independent_cycle(s,c,None,lookup=Mock(),sha=SHA,env=env,retest=r,offline=nullcontext)

def test_independent_checkpoint():
    h,c,r=fixture();s=setup_store(h);x=cycle(h,c,r,s);assert x['handoff_revision']==1;s.append.assert_called_once_with(m.REVIEW_KEY,x,expected_revision=0)

@pytest.mark.parametrize('change',[{'VERCEL_ENV':'production'},{'GITHUB_EVENT_NAME':'schedule'},{'HDVIA_AUTOMATION_STOP':'1'},{'GITHUB_SHA':'b'*40}])
def test_scope_gate(change):
    h,c,r=fixture();s=setup_store(h)
    with pytest.raises(ValueError):cycle(h,c,r,s,{**ENV,**change})
    s.current.assert_not_called()

def test_unconfirmed_commit():
    h,c,r=fixture();s=setup_store(h);s.append.return_value='STALE_REVISION'
    with pytest.raises(ValueError):cycle(h,c,r,s)

def test_concurrent_handoff_advance():
    h,c,r=fixture();s=setup_store(h);cp=s.current.side_effect(m.HANDOFF_KEY);s.current.side_effect=[cp,None,{**cp,'revision':2}]
    with pytest.raises(ValueError):cycle(h,c,r,s)
    s.append.assert_not_called()

def test_busy():
    h,c,r=fixture();s=setup_store(h);s.catalog_execution_guard.return_value=nullcontext(False);assert cycle(h,c,r,s)['state']=='BUSY';s.current.assert_not_called()

def test_uses_same_guard_as_collector():
    h,c,r=fixture();s=setup_store(h);cycle(h,c,r,s);s.catalog_execution_guard.assert_called_once_with(m.HANDOFF_KEY)

def test_pair_requires_exact_handoff_revision():
    h,c,r=fixture();s=setup_store(h)
    with pytest.raises(ValueError,match='Handoff revision differs'):
        m.run_independent_cycle(s,c,None,lookup=Mock(),sha=SHA,env=ENV,retest=r,offline=nullcontext,expected_handoff_revision=2)
    r.assert_not_called();s.append.assert_not_called()

def test_pair_accepts_exact_handoff_revision():
    h,c,r=fixture();s=setup_store(h)
    result=m.run_independent_cycle(s,c,None,lookup=Mock(),sha=SHA,env=ENV,retest=r,offline=nullcontext,expected_handoff_revision=1)
    assert result['handoff_revision']==1


def test_editorial_action_distinguishes_missing_scope_and_evidence():
    h,c,r=fixture()
    orig=c.pending_quality_review.side_effect
    for action,expected in (('REVIEW_MISSING_SCOPE','REMAINING_CLAIM_SCOPE_REQUIRED'),
                            ('REVIEW_MISSING_EVIDENCE','EXACT_EVIDENCE_REQUIRED'),
                            ('REVIEW_EXACT_CANDIDATE','IDENTITY_AND_FULL_EVIDENCE_REVIEW')):
        c.pending_quality_review.side_effect=lambda t:{**orig(t),'next_action':action}
        out=run(h,c,r)['rows'][0]
        assert out['editorial']['editorial_action']==expected
        assert out['editorial']['claim_verified'] is False and out['quality_gap_closed'] is False
    r.assert_not_called()

def test_editorial_reference_metadata_is_not_claim():
    h,c,r=fixture()
    identity={**h['review_identities'][0],'entity':'Huế'}
    loc={k:identity[k] for k in ('task_id','entity_id','question','domain')}
    loc.update(revision=123,source_url='https://vi.wikipedia.org/w/index.php?oldid=123')
    row={**c.pending_quality_review.side_effect(identity),'next_action':'REVIEW_EXACT_CANDIDATE',
         'reference_review_locator':loc}
    receipt={**loc,'subject':'Huế','reference_only':True,'identity_verified':False,
             'claim_verified':False,'publication_authorized':False,'reference_tasks':[]}
    lookup=Mock(return_value=receipt)
    out=m.editorial_diagnostic(row,identity,reference_lookup=lookup)
    lookup.assert_called_once_with(identity,123)
    assert out['reference_state']=='EXACT_REFERENCE_METADATA_CONFIRMED_NOT_VERIFIED'
    assert out['claim_verified'] is False and out['source_access_granted'] is False
    lookup.return_value=None
    assert m.editorial_diagnostic(row,identity,reference_lookup=lookup)['reference_state']=='HOLD_MISSING_DURABLE_REFERENCE'
    lookup.return_value={**receipt,'claim_verified':True}
    with pytest.raises(ValueError):m.editorial_diagnostic(row,identity,reference_lookup=lookup)

def test_editorial_scope_mismatch_blocks_lookup():
    h,c,r=fixture()
    identity=h['review_identities'][0]
    row={**c.pending_quality_review.side_effect(identity),'next_action':'REVIEW_EXACT_CANDIDATE',
         'reference_review_locator':{'task_id':'other'}}
    lookup=Mock()
    with pytest.raises(ValueError):m.editorial_diagnostic(row,identity,reference_lookup=lookup)
    lookup.assert_not_called()


@pytest.mark.parametrize('change',['none','missing_marker','changed_handoff','changed_completion'])
def test_issue64_transition_reaches_fresh_independent_review(change):
    from qa.checkpoint_transition import LEGACY_SHA, TRANSITION_KEY
    from qa.unified_learning_handoff import _digest
    h,c,r=fixture(2)
    original=c.pending_quality_review.side_effect
    c.pending_quality_review.side_effect=lambda t:{**original(t),'next_action':'REVIEW_MISSING_EVIDENCE'}
    historical={**run(h,c,r),'target_sha':LEGACY_SHA,'handoff_revision':1}
    prior={'task_key':m.REVIEW_KEY,'revision':1,'payload':historical}
    cp={'task_key':m.HANDOFF_KEY,'revision':2,'payload':{
        'target_sha':SHA,'learning_handoff':h,'handoff_revision':2}}
    marker={'task_key':TRANSITION_KEY,'revision':1,'payload':{
        'old_sha':LEGACY_SHA,'target_sha':SHA,'handoff_revision':2,
        'old_review_revision':1,'handoff_digest':_digest(cp['payload']),'inventory_digest':'a'*64,
        'publication_authorized':False}}
    if change=='changed_handoff':
        cp['payload']['cursor']='changed'
    if change=='changed_completion':
        c.pending_quality_review.side_effect=lambda t:{**original(t),
            'next_action':'REVIEW_MISSING_EVIDENCE','record_id':'new-record'}
    records={m.HANDOFF_KEY:cp,m.REVIEW_KEY:prior,
             TRANSITION_KEY:None if change=='missing_marker' else marker}
    store=Mock()
    store.catalog_execution_guard.return_value=nullcontext(True)
    store.current.side_effect=lambda key:deepcopy(records.get(key))
    store.append.return_value='COMMITTED'
    if change!='none':
        with pytest.raises(ValueError):cycle(h,c,r,store)
        store.append.assert_not_called()
    else:
        result=cycle(h,c,r,store)
        assert result['target_sha']==SHA and result['handoff_revision']==2
        assert result['reviewed']==2 and result['actual_answer_retests']==0
        assert result['publication_authorized'] is False
        store.append.assert_called_once_with(m.REVIEW_KEY,result,expected_revision=1)
    r.assert_not_called()
