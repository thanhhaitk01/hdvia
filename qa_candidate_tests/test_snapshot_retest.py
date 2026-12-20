import importlib.util
from pathlib import Path
from contextlib import contextmanager
from contextvars import ContextVar
import json
import pytest
spec=importlib.util.spec_from_file_location('unified_review_feedback_snapshot',Path(__file__).parents[1]/'qa/unified_review_feedback.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def raw(rev=1):return (json.dumps({'knowledge_id':'k1','revision':rev,'value':'data'}),)

def fixture(snapshots):
    scope=ContextVar('scope',default=None); locked=False; events=[]
    class Ledger:
        def snapshot(self):
            assert not locked,'DB read while network disabled'
            events.append('snapshot');return snapshots.pop(0)
    @contextmanager
    def offline():
        nonlocal locked
        locked=True;events.append('lock')
        try:yield
        finally:locked=False;events.append('unlock')
    def retest(row,engine,*,lookup):
        assert locked
        assert scope.get()==[(None,raw())]
        data=lookup('k1');data['value']='mutated'
        assert lookup('k1')['value']=='data' and lookup('absent') is None
        events.append('answer')
        return {'state':'TRACEABLE_ACTUAL_ANSWER_EDITORIAL_REVIEW_REQUIRED','actual_answer_retested':True,'contract_pass':True,'quality_gap_closed':False,'publication_authorized':False}
    return scope,Ledger(),offline,retest,events

def test_no_db_reads_inside_offline():
    s,l,o,r,e=fixture([raw(),raw()]);v=m.snapshot_retest({},None,ledger=l,retest=r,offline=o,scope_var=s)
    assert v['contract_pass'] and e==['snapshot','lock','answer','unlock','snapshot'] and s.get() is None

def test_changed_snapshot_invalidates_pass():
    s,l,o,r,e=fixture([raw(),raw(2)]);v=m.snapshot_retest({},None,ledger=l,retest=r,offline=o,scope_var=s)
    assert v['state']=='HOLD_LEDGER_CHANGED_DURING_RETEST' and not v['contract_pass'] and not v['revision_unchanged'] and not v['quality_gap_closed']

def test_context_reset_on_failure():
    s,l,o,r,e=fixture([raw()]);s.set('old')
    def broken(*a,**k):raise RuntimeError('fail')
    with pytest.raises(RuntimeError):m.snapshot_retest({},None,ledger=l,retest=broken,offline=o,scope_var=s)
    assert s.get()=='old' and e==['snapshot','lock','unlock']

@pytest.mark.parametrize('bad',[(),('null',),('bad',),raw()+raw(),(json.dumps({'knowledge_id':'k1','revision':True}),),['not a tuple']])
def test_invalid_snapshot_rejected_before_answer(bad):
    s,l,o,r,e=fixture([bad]);
    with pytest.raises(ValueError):m.snapshot_retest({},None,ledger=l,retest=r,offline=o,scope_var=s)
    assert e==['snapshot']
