from research_task_admission import admission,local_execution_guard
from intelligence_orchestrator import IntelligenceOrchestrator

BASE={"task_id":"qa:one","entity_id":"dst:hoi-an","entity":"Hội An","domain":"HISTORY",
      "question":"Lịch sử Hội An","publication_policy":"REVIEW_REQUIRED",
      "curator_approved_for_publication":False}

def test_duplicate_and_conflict_preserve_other_work():
    other={**BASE,"task_id":"qa:two","question":"Di sản Hội An"}
    rows,dups,conflicts=admission([BASE,{**BASE,"created_at":"later"},other],300)
    assert len(rows)==2 and dups==1 and conflicts==0
    rows,dups,conflicts=admission([BASE,other,{**BASE,"execution_authorized":False}],300)
    assert rows==[other] and conflicts==1

def test_local_guard_excludes_same_id_and_releases(tmp_path):
    with local_execution_guard(tmp_path,"qa:one") as first:
        assert first
        with local_execution_guard(tmp_path,"qa:one") as second:
            assert not second
        with local_execution_guard(tmp_path,"qa:two") as independent:
            assert independent
    with local_execution_guard(tmp_path,"qa:one") as resumed:
        assert resumed

def run(orch,tasks):
    calls=[]
    def collect(task,limit=5):
        calls.append(task["task_id"])
        return {"ok":False,"observations":[],"sources":[]}
    orch.collector.collect=collect
    result=orch.execute_research_cycle({"research":{"tasks":tasks}},
               max_tasks=2,source_limit=1,generate_followups=False)
    return calls,result

def test_actual_cycle_does_not_repeat_unresolved_task(mock_research_root):
    orch=IntelligenceOrchestrator(mock_research_root)
    other={**BASE,"task_id":"qa:two","question":"Di sản Hội An"}
    calls,result=run(orch,[BASE,dict(BASE),other])
    assert calls==["qa:one","qa:two"]
    assert result["skipped_duplicate_tasks"]==1
    assert result["executed_tasks"]==2

def test_actual_cycle_never_runs_conflicting_permission(mock_research_root):
    orch=IntelligenceOrchestrator(mock_research_root)
    other={**BASE,"task_id":"qa:two","question":"Di sản Hội An"}
    calls,result=run(orch,[BASE,other,{**BASE,"source_read_authorized":False}])
    assert calls==["qa:two"]
    assert result["held_conflicting_task_ids"]==1

def test_actual_cycle_skips_busy_id(mock_research_root):
    orch=IntelligenceOrchestrator(mock_research_root)
    with local_execution_guard(orch.runtime_root,BASE["task_id"]):
        calls,result=run(orch,[BASE])
    assert not calls
    assert result["skipped_busy_tasks"]==1


def test_followup_handoff_requires_exact_children_and_preserved_scope():
    from research_task_admission import confirmed_followups
    from knowledge_ledger import LedgerUnavailable
    import pytest
    a={**BASE,"parent_task_id":"qa:parent","review_only":True,
       "execution_authorized":False,"source_read_authorized":False}
    b={**a,"task_id":"qa:two","question":"Fixture child"}
    assert confirmed_followups([a,b],[{**b,"_shared_task_revision":1},a])[0]==a
    for saved in ([a],[a,a],[a,{**b,"entity_id":"qa:other"}],
                  [a,{**b,"execution_authorized":True}],
                  [a,{**b,"review_only":False}],
                  [a,{**b,"publication_policy":"AUTO"}]):
        with pytest.raises(LedgerUnavailable):
            confirmed_followups([a,b],saved)


def test_retained_shared_task_cannot_fallback_to_file_executor(mock_research_root):
    orch=IntelligenceOrchestrator(mock_research_root)
    assert orch.memory._shared is None
    calls,result=run(orch,[{**BASE,"_retained_recovery":True}])
    assert not calls
    assert result["skipped_held_tasks"]==1
    assert result["executed_tasks"]==0


def test_stopped_shared_recovery_does_not_read_queue(tmp_path,monkeypatch):
    from unittest.mock import Mock
    orch=IntelligenceOrchestrator(tmp_path)
    monkeypatch.setattr(orch.memory,"_shared",Mock())
    refresh=Mock(side_effect=AssertionError("Stopped worker must not read the queue"))
    monkeypatch.setattr(orch.memory,"refresh",refresh)
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
    assert orch.retained_followup_batch(limit=1)==[]
    refresh.assert_not_called()


def test_admission_snapshots_nested_scope_and_detects_reused_rows():
    from copy import deepcopy
    original={**BASE,"required_claim_scopes":[{"entity_id":"qa:a","topic_id":"topic:09"}]}
    expected=deepcopy(original)
    rows,dups,conflicts=admission([original],300)
    original["required_claim_scopes"][0]["entity_id"]="qa:b"
    assert rows==[expected] and dups==conflicts==0
    def reused():
        task=deepcopy(expected)
        yield task
        task["required_claim_scopes"][0]["entity_id"]="qa:other"
        yield task
    rows,dups,conflicts=admission(reused(),300)
    assert rows==[] and dups==0 and conflicts==1
