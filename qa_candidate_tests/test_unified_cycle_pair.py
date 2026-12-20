from pathlib import Path
import importlib.util
from unittest.mock import Mock
import pytest
spec=importlib.util.spec_from_file_location('unified_cycle_pair',Path(__file__).parents[1]/'qa/unified_cycle_pair.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
from apply_preview_handoff import updated_workflow,WORKFLOW_ANCHOR,updated_source,ANCHOR,REPORT,git_blob
SHA='a'*40
ENV={'VERCEL_ENV':'qa','GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'thanhhaitk01/hdvia','GITHUB_REF':'refs/heads/qa/issue-59-release-gate','GITHUB_EVENT_NAME':'workflow_dispatch','GITHUB_SHA':SHA,'HDVIA_UNIFIED_PREVIEW_SHA':SHA,'HDVIA_KNOWLEDGE_LEDGER_BACKEND':'postgres','HDVIA_TASK_CHECKPOINT_BACKEND':'postgres','HDVIA_AUTOMATION_STOP':'0'}
COL={'state':'CYCLE_REVIEW_REQUIRED','target_sha':SHA,'handoff_revision':7,'publication_authorized':False,'published':0,'external_ai_calls':0,'production_writes':0,'quality_gaps_closed':0,'executed_tasks':2}
REV={'state':'INDEPENDENT_REVIEW_REQUIRED','target_sha':SHA,'handoff_revision':7,'publication_authorized':False,'quality_gaps_closed':0,'score_delta':0,'all_processes_running':False,'reviewed':3,'actual_answer_retests':1}

def test_pair():
    r=Mock(side_effect=[COL,REV]);out=m.run_pair({**ENV,m.REVISION_ENV:'old'},SHA,runner=r)
    assert out['actual_answer_retests']==1 and out['quality_gaps_closed']==0
    assert m.REVISION_ENV not in r.call_args_list[0].args[1]
    assert r.call_args_list[1].args[1][m.REVISION_ENV]=='7'

@pytest.mark.parametrize('change',[{'state':'BUSY'},{'handoff_revision':0},{'target_sha':'b'*40},{'published':1},{'production_writes':False},{'publication_authorized':True}])
def test_collector_hold(change):
    r=Mock(side_effect=[{**COL,**change},REV]);
    with pytest.raises(RuntimeError):m.run_pair(ENV,SHA,runner=r)
    assert r.call_count==1

@pytest.mark.parametrize('change',[{'state':'BUSY'},{'handoff_revision':8},{'target_sha':'b'*40},{'score_delta':1},{'quality_gaps_closed':1},{'actual_answer_retests':4},{'all_processes_running':True}])
def test_review_hold(change):
    with pytest.raises(RuntimeError):m.run_pair(ENV,SHA,runner=Mock(side_effect=[COL,{**REV,**change}]))

@pytest.mark.parametrize('change',[{'VERCEL_ENV':'production'},{'GITHUB_EVENT_NAME':'schedule'},{'HDVIA_AUTOMATION_STOP':'1'}])
def test_scope(change):
    r=Mock()
    with pytest.raises(RuntimeError):m.run_pair({**ENV,**change},SHA,runner=r)
    r.assert_not_called()

def test_workflow_change_is_exact():
    new=updated_workflow('before\n'+WORKFLOW_ANCHOR+'after\n');assert new=='before\n        run: python -m qa.unified_cycle_pair\nafter\n'
    with pytest.raises(ValueError):updated_workflow(new)
    with pytest.raises(ValueError):updated_workflow(WORKFLOW_ANCHOR*2)

def test_collector_report_revision():
    assert '"handoff_revision":(checkpoint["revision"] if checkpoint else 0)+1' in updated_source(ANCHOR+REPORT)

def test_git_blob():
    assert git_blob(b'')=='e69de29bb2d1d6434b8b29ae775ad8c2e48c5391'
