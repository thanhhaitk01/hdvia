"""Stop, resource and quality signals across existing research boundaries."""
import os
import pytest
from unittest.mock import patch, Mock
from intelligence_orchestrator import IntelligenceOrchestrator
from research_task_admission import validate_cycle_limits
from internet_acquisition_pipeline import run
from research_result_evaluator import ResearchResultEvaluator
from provider_budget import provider_budget, remaining
from selfqa_feedback_loop import offline

@pytest.mark.parametrize("limits", [(True,1,1),(101,1,1),(1,11,1),(1,1,1001),(0,1,1)])
def test_cycle_budget_rejects_invalid_limits(limits):
    with pytest.raises(ValueError):
        validate_cycle_limits(*limits)

def test_stopped_orchestrator_does_not_call_collector(tmp_path):
    orch=IntelligenceOrchestrator(tmp_path)
    collector=Mock()
    orch.collector=collector
    task={"task_id":"qa:stop","entity_id":"qa:one","entity":"Fixture","domain":"HISTORY","question":"Fixture?"}
    with offline(), patch.dict(os.environ,{"HDVIA_AUTOMATION_STOP":"1"}):
        result=orch.execute_research_cycle({"research":{"tasks":[task]}},max_tasks=1)
    assert result["stopped"] and result["executed_tasks"]==0
    collector.collect.assert_not_called()

def test_stop_during_fetch_preserves_open_quality_task():
    task={"task_id":"qa:stop","entity_id":"qa:one","entity":"Fixture","domain":"HISTORY","question":"Fixture?"}
    collector=Mock()
    def fetch(*args,**kwargs):
        os.environ["HDVIA_AUTOMATION_STOP"]="1"
        return {"sources":[],"observations":[]}
    collector.collect.side_effect=fetch
    validation=Mock()
    validation.validate_observations.return_value={}
    evidence=Mock()
    evidence.assess.return_value={"status":"VERIFIED","selected":{"value":"Synthetic fixture"}}
    promoter=Mock()
    with offline(), patch.dict(os.environ,{"HDVIA_AUTOMATION_STOP":"0"}):
        result=run(task,collector,validation,evidence,promoter,source_limit=1)
    assert result["promotion"]["reason"]=="AUTOMATION_STOPPED"
    promoter.promote.assert_not_called()
    evaluation=ResearchResultEvaluator().evaluate(task,result["evidence"],[],pipeline=result)
    assert evaluation["decision"]=="ESCALATE"
    assert not evaluation["quality_gap_closed"]

@pytest.mark.parametrize("seconds",[True,float("nan"),float("inf"),0,-1])
def test_provider_budget_rejects_invalid_deadlines(seconds):
    with pytest.raises(ValueError):
        with provider_budget(seconds):
            pass

def test_nested_provider_budget_cannot_extend_parent():
    with provider_budget(1):
        with provider_budget(120):
            assert 0 <= remaining() <= 1
