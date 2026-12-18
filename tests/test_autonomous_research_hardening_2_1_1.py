import tempfile
from pathlib import Path
from intelligence_orchestrator import IntelligenceOrchestrator
from memory_brain import MemoryBrain


def test_single_source_stays_candidate_and_generates_followup():
    with tempfile.TemporaryDirectory() as td:
        orch=IntelligenceOrchestrator(Path(td))
        task={"task_id":"r1","question_id":"q:fixture-parent","topic_id":"topic:09","entity_id":"e1","entity":"Hội An","domain":"HISTORY","question":"Lịch sử Hội An"}
        cycle={"research":{"tasks":[task]}}
        fake={"ok":True,"observations":[{"claim_key":"e1|history","entity":"Hội An","question":"Lịch sử Hội An","source":"wikipedia","value":"Thông tin lịch sử","confidence":0.92}]}
        orch.collector.collect=lambda *a,**k: fake
        result=orch.execute_research_cycle(cycle,max_tasks=1,source_limit=2)
        assert result["verified_claims"]==0
        assert result["candidate_claims"]==1
        assert result["followup_questions"]>0
        assert result["next_research_tasks"]>0
        assert result["promoted_claims"]==0
        reloaded = MemoryBrain(Path(td)).data["tasks"]
        children = result["next_tasks"]
        assert len({child["question_id"] for child in children}) == len(children)
        assert {child["reason"] for child in children} == {"VALIDATION_CANDIDATE", "ADAPTIVE_RESEARCH_DEPTH"}
        for child in children:
            saved = reloaded[child["task_id"]]
            assert saved["question_id"] == child["question_id"]
            assert saved["parent_task_id"] == "r1"
            assert saved["parent_question_id"] == "q:fixture-parent"
            assert saved["topic_id"] == "topic:09"
            assert saved["reason"] == child["reason"]


def test_two_independent_agreeing_sources_are_verified_and_promoted():
    with tempfile.TemporaryDirectory() as td:
        orch=IntelligenceOrchestrator(Path(td))
        task={"task_id":"r2","entity_id":"e2","entity":"Hội An","domain":"HISTORY","question":"Di sản Hội An"}
        cycle={"research":{"tasks":[task]}}
        fake={"ok":True,"observations":[
            {"claim_key":"e2|heritage","entity":"Hội An","question":"Di sản Hội An","source":"wikipedia","source_family":"wikimedia","value":"Phố cổ Hội An","confidence":0.92},
            {"claim_key":"e2|heritage","entity":"Hội An","question":"Di sản Hội An","source":"unesco","source_family":"unesco","value":"Phố cổ Hội An","confidence":0.96},
        ]}
        orch.collector.collect=lambda *a,**k: fake
        result=orch.execute_research_cycle(cycle,max_tasks=1,source_limit=3)
        assert result["verified_claims"]==1
        assert result["promoted_claims"]==1
        assert result["next_research_tasks"]==0
        assert (Path(td)/"data/warehouse/validated_knowledge.jsonl").exists()

def test_same_family_agreement_cannot_verify_or_promote_even_with_claimed_independence(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)
    task = {"task_id":"same-family","question_id":"q:same-family","entity_id":"e2",
            "entity":"Hội An","domain":"HISTORY","question":"Di sản Hội An"}
    observations = [
        {"claim_key":"e2|heritage","entity_id":"e2","entity":"Hội An",
         "question":"Di sản Hội An","domain":"HISTORY","source":source,
         "source_family":label,"value":"Phố cổ Hội An","confidence":0.96}
        for source, label in (("wikipedia","wikimedia"),("wikidata","official"))
    ]
    orch.collector.collect = lambda *a, **k: {"ok":True,"observations":observations}
    result = orch.execute_research_cycle({"research":{"tasks":[task]}},max_tasks=1,source_limit=2)
    assert result["verified_claims"] == 0
    assert result["promoted_claims"] == 0
    assert result["candidate_claims"] == 1
    assert result["next_research_tasks"] > 0
    assert not (tmp_path / "data/warehouse/validated_knowledge.jsonl").exists()

def test_held_operational_tasks_do_not_starve_eligible_research(tmp_path):
    from selfqa_feedback_loop import offline
    orch=IntelligenceOrchestrator(tmp_path)
    base={"entity_id":"dst:hoi-an","entity":"Hội An","domain":"HISTORY"}
    held=[{**base,"task_id":f"held-{i}","question_id":f"held:{i}",
           "domain":"SERVICE","question":"Dịch vụ đang hoạt động?",
           "review_only":True,"execution_authorized":False,
           "source_read_authorized":False,"publication_policy":"REVIEW_REQUIRED"}
          for i in range(52)]
    eligible=[{**base,"task_id":f"eligible-{i}","question_id":f"eligible:{i}",
               "question":f"Kiểm thử lịch sử {i}","publication_policy":"REVIEW_REQUIRED",
               "curator_approved_for_publication":False} for i in range(2)]
    calls=[]
    def collect(task,limit=5):
        calls.append(task["task_id"])
        return {"ok":False,"observations":[],"sources":[]}
    orch.collector.collect=collect
    with offline():
        result=orch.execute_research_cycle({"research":{"tasks":[*held,*eligible]}},
                                           max_tasks=1,source_limit=1,generate_followups=False)
    assert calls==["eligible-0"]
    assert result["skipped_held_tasks"]==52
    assert result["executed_tasks"]==1
    assert result["promoted_claims"]==0


def test_local_followup_return_cap_does_not_discard_durable_children(tmp_path, monkeypatch):
    from selfqa_feedback_loop import offline
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
    orch = IntelligenceOrchestrator(tmp_path)
    task = {"task_id":"r:local-cap", "question_id":"q:local-cap",
            "entity_id":"dst:hoi-an","entity":"Hội An","domain":"HISTORY",
            "question":"Lịch sử Hội An"}
    orch.collector.collect = lambda *a, **k: {"ok":False,"observations":[],"sources":[]}
    with offline():
        result = orch.execute_research_cycle({"research":{"tasks":[task]}},
            max_tasks=1, source_limit=1, followup_task_limit=1)
    assert result["followup_questions"] > 1
    assert result["next_research_tasks"] == 1
    assert result["durably_queued_followups"] == result["followup_questions"]
    saved = MemoryBrain(tmp_path).data["tasks"]
    children = [r for r in saved.values() if r.get("parent_task_id") == task["task_id"]]
    assert len(children) == result["followup_questions"]
    assert result["promoted_claims"] == 0


def test_local_child_persistence_failure_prevents_parent_completion(tmp_path, monkeypatch):
    import pytest
    from selfqa_feedback_loop import offline
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
    orch = IntelligenceOrchestrator(tmp_path)
    task = {"task_id":"r:local-fail", "question_id":"q:local-fail",
            "entity_id":"dst:hoi-an","entity":"Hội An","domain":"HISTORY",
            "question":"Lịch sử Hội An"}
    orch.collector.collect = lambda *a, **k: {"ok":False,"observations":[],"sources":[]}
    def fail(*a, **k):
        raise OSError("injected queue persistence failure")
    monkeypatch.setattr(orch.memory, "remember_tasks", fail)
    with offline(), pytest.raises(OSError, match="injected queue persistence failure"):
        orch.execute_research_cycle({"research":{"tasks":[task]}},
            max_tasks=1, source_limit=1, followup_task_limit=1)
    assert orch.completion_ledger.get(task) is None
