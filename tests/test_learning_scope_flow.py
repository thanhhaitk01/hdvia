# Offline flow regression: use actual worker/planner/ledgers, substitute only
# source selection, gap detection, ranking and verified-knowledge lookup.
import pytest
from contextlib import nullcontext
import continuous_learning_worker as worker
from adaptive_research_engine import AdaptiveResearchEngine
from research_brain import ResearchBrain
from research_completion_ledger import ResearchCompletionLedger
from autonomous_learning_memory import AutonomousLearningMemory
from research_evidence_ledger import ResearchEvidenceLedger

@pytest.fixture(autouse=True)
def offline_dependencies(monkeypatch):
    class Gap:
        def from_record(self, record):
            # Match the production gap detector's empty-question contract.
            question = str(record.get('question') or record.get('query') or '').strip()
            if not question:
                return []
            return [{'question': question, 'domain': record['domain'],
                     'required_freshness_hours': 168, 'severity': .5}]
    class Changes:
        def batch(self): return nullcontext(self)
        def __init__(self, state_path=None):
            self.state_path = state_path
    class Rank:
        def rank(self, tasks):
            return tasks
    monkeypatch.setattr(worker, 'KnowledgeGapEngine', Gap)
    monkeypatch.setattr(worker, 'KnowledgeChangeDetector', Changes)
    monkeypatch.setattr(worker, 'LearningPriorityEngine', Rank)
    monkeypatch.setattr(worker, 'load_current_ledger', lambda path: [])
    monkeypatch.setattr(ResearchBrain, 'source_plan', lambda self, domain: ['fixture'])

PARENT={'task_id':'r:parent','question_id':'q:parent','entity_id':'poi:1','entity':'Hội An','domain':'HISTORY','topic_id':'topic:09','related_entity_id':'poi:2','publication_policy':'REVIEW_REQUIRED'}

def planned(parent=PARENT):
    return ResearchBrain().plan(AdaptiveResearchEngine().followups(parent, {'status':'CANDIDATE'},max_questions=1))[0]

@pytest.mark.usefixtures("model_research_stop")
def test_sandbox_pipeline_preserves_review_and_scope(tmp_path):
    t=planned()
    result=worker.run_once([t],sandbox_root=tmp_path)
    child,=result['tasks']
    for k in ('topic_id','related_entity_id','question_id','parent_task_id','publication_policy'):
        assert child[k]==t[k]
    evidence={'source':'fixture','source_url':'https://example.invalid/a','value':'fixture'}
    assert ResearchEvidenceLedger(tmp_path).record(child,[evidence])['written']==1
    completion=ResearchCompletionLedger(tmp_path)
    completion.mark(child,{'decision':'DONE'},{'status':'CANDIDATE_REVIEW'})
    memory=AutonomousLearningMemory(tmp_path)
    memory.remember(child,{'decision':'DONE'},{'status':'CANDIDATE_REVIEW'})
    other=dict(child, related_entity_id='poi:3')
    assert not completion.is_completed(other)
    assert ResearchEvidenceLedger(tmp_path).record(other,[evidence])['written']==1
    assert not memory.remember(other,{'decision':'DONE'},{'status':'CANDIDATE_REVIEW'}).get('idempotent')

@pytest.mark.usefixtures("model_research_stop")
def test_dedup_before_cap(tmp_path):
    a=planned(); b=dict(a,topic_id='topic:12',question_id='q:other')
    assert worker.run_once([a,a,b],sandbox_root=tmp_path,task_cap=2)['task_count']==2

@pytest.mark.usefixtures("model_research_stop")
def test_normal_path_scope_is_preserved(tmp_path, monkeypatch):
    # Never use real production paths: redirect all state paths into tmp_path.
    monkeypatch.setattr(worker,'BASE',tmp_path)
    monkeypatch.setattr(worker,'STATE',tmp_path/'state.json')
    monkeypatch.setattr(worker,'CAND',tmp_path/'candidates.json')
    t=planned()
    child,=worker.run_once([t])['tasks']
    assert child.get('topic_id')==t['topic_id']
    assert child.get('related_entity_id')==t['related_entity_id']
    assert child['publication_policy']=='REVIEW_REQUIRED'
    assert child['curator_approved_for_publication'] is False
    assert 'provenance' not in child

@pytest.mark.usefixtures("model_research_stop")
def test_normal_path_does_not_inherit_unheld_scope(tmp_path,monkeypatch):
    monkeypatch.setattr(worker,'BASE',tmp_path)
    monkeypatch.setattr(worker,'STATE',tmp_path/'state.json')
    monkeypatch.setattr(worker,'CAND',tmp_path/'candidates.json')
    t={k:v for k,v in planned().items() if k not in ('publication_policy','curator_approved_for_publication')}
    t['provenance']={'fixture':'not a trusted receipt'}
    child,=worker.run_once([t])['tasks']
    assert 'topic_id' not in child and 'provenance' not in child

@pytest.mark.usefixtures("model_research_stop")
def test_held_normal_path_does_not_copy_sandbox_provenance(tmp_path,monkeypatch):
    monkeypatch.setattr(worker,'BASE',tmp_path)
    monkeypatch.setattr(worker,'STATE',tmp_path/'state.json')
    monkeypatch.setattr(worker,'CAND',tmp_path/'candidates.json')
    t=dict(planned(),provenance={'fixture':'not a trusted receipt'})
    child,=worker.run_once([t])['tasks']
    assert child['topic_id']==t['topic_id'] and 'provenance' not in child


@pytest.mark.usefixtures("model_research_stop")
def test_worker_reuses_one_ledger_snapshot_and_refreshes_next_cycle(tmp_path,monkeypatch):
    calls = []
    url = "https://example.invalid/fixture"
    record = {"entity_id":"poi:1","entity":"Hội An","domain":"HISTORY",
              "question":"Fixture 1","knowledge_id":"k:fixture","topic_id":"topic:09",
              "status":"VERIFIED","sources":[url],
              "provenance":[{"url":url,"source":"QA","locator":"p.1"}]}
    rows = [record]
    def read(path):
        calls.append(path)
        return rows
    monkeypatch.setattr(worker,"load_current_ledger",read)
    tasks = [{"entity_id":"poi:1","entity":"Hội An","domain":"HISTORY",
              "question":f"Fixture {i}"} for i in range(1,5)]
    first = worker.run_once(tasks,sandbox_root=tmp_path)
    assert first["skipped_verified_tasks"] == 1
    assert first["task_count"] == 3 and len(calls) == 1
    rows[:] = [{**record,"status":"REVOKED"}]
    second = worker.run_once(tasks,sandbox_root=tmp_path)
    assert second["skipped_verified_tasks"] == 0
    assert second["task_count"] == 4 and len(calls) == 2


@pytest.mark.usefixtures("model_research_stop")
def test_national_hold_survives_gap_and_refresh_and_queue_replay(tmp_path, monkeypatch):
    import json
    class Changes:
        def batch(self): return nullcontext(self)
        def __init__(self, *args): pass
        def observe(self, *args, **kwargs): return {}
        def classify(self, *args, **kwargs): return "STALE"
    monkeypatch.setattr(worker, "KnowledgeChangeDetector", Changes)
    parent = {**PARENT, "entity_id":"adm:48", "question_id":"national:fixture",
              "knowledge_key":"fixture:shared", "knowledge_value":"fixture",
              "question":"Fixture national scope question?",
              "publication_policy":"REVIEW_REQUIRED", "curator_approved_for_publication":False,
              "execution_authorized":True, "source_read_authorized":True, "review_only":False,
              "publication_authorized":True}
    for _ in range(2):
        result = worker.run_once([parent], sandbox_root=tmp_path)
        assert result["task_count"] == 2
        for task in result["tasks"]:
            assert task["national_scope_id"] == "national:fixture"
            assert task["question_id"] == parent["question_id"]
            assert task["topic_id"] == parent["topic_id"]
            assert task["review_only"] is True
            assert task["execution_authorized"] is False and task["source_read_authorized"] is False
            assert task["curator_approved_for_publication"] is False
            assert task["publication_authorized"] is False
        saved = json.loads((tmp_path/"data/acquisition"/worker.CAND.name).read_text())
        assert len(saved["items"]) == 2
        assert all(row["review_only"] and not row["execution_authorized"] for row in saved["items"])


def test_entity_discovery_does_not_reconstruct_held_national_queue(tmp_path, monkeypatch):
    import json
    import autonomous_learning_loop as loop
    monkeypatch.setattr(loop, "BASE", tmp_path)
    path = tmp_path/"data/acquisition/continuous_learning_candidates.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"items":[
        {"entity":"Fixture held", "entity_id":"qa:held", "national_scope_id":"national:fixture",
         "review_only":True, "execution_authorized":False},
        {"entity":"Fixture ordinary", "entity_id":"qa:ordinary"}
    ]}))
    entities = loop.discover_entities()
    ids = {row["entity_id"] for row in entities}
    assert "qa:held" not in ids and "qa:ordinary" in ids


@pytest.mark.usefixtures("model_research_stop")
def test_explicit_missing_scope_survives_completed_ledger_and_replay(tmp_path,monkeypatch):
    import json
    task={"entity_id":"poi:1","entity":"Hội An","domain":"HISTORY","question":"Fixture",
          "answer_scope_gaps":["missing chronology"]}
    ledger=ResearchCompletionLedger(tmp_path)
    ledger.mark(task,{"decision":"DONE"},{"status":"VERIFIED"})
    for _ in range(2):
        result=worker.run_once([task],sandbox_root=tmp_path)
        assert result["task_count"]==1
        assert result["tasks"][0]["scope_incomplete"] is True
        saved=json.loads((tmp_path/"data/acquisition"/worker.CAND.name).read_text())
        assert len(saved["items"])==1 and saved["items"][0]["scope_incomplete"] is True


def test_continuous_review_handoff_preserves_exact_scope_without_authority(tmp_path,monkeypatch):
    import json
    import autonomous_learning_loop as loop
    monkeypatch.setattr(loop,"BASE",tmp_path)
    path=tmp_path/"data/acquisition/continuous_learning_candidates.json"
    path.parent.mkdir(parents=True)
    a={**PARENT,"task_type":"KNOWLEDGE_GAP","question":"Fixture question",
       "execution_authorized":True,"source_read_authorized":True,"scope_incomplete":True}
    b=dict(a,related_entity_id="poi:3")
    path.write_text(json.dumps({"items":[a,a,b,{"entity_id":"qa:missing","task_type":"KNOWLEDGE_REFRESH"}]}))
    report=loop.continuous_task_review_handoff(tmp_path)
    assert report["received"]==2 and report["duplicates"]==1 and report["incomplete"]==1
    assert {r["related_entity_id"] for r in report["task_preview"]}=={"poi:2","poi:3"}
    assert all(r["review_only"] and not r["execution_authorized"] and not r["source_read_authorized"]
               and r["scope_incomplete"] and r["topic_id"]=="topic:09"
               for r in report["task_preview"])
    assert loop.continuous_task_review_handoff(tmp_path)==report
    assert not any(r.get("entity_id")=="poi:1" for r in loop.discover_entities())


@pytest.mark.usefixtures("model_research_stop")
def test_candidate_backpressure_preserves_unresolved_tasks_and_last_scheduler_receipt(tmp_path,monkeypatch):
    from selfqa_feedback_loop import offline
    monkeypatch.setattr(worker,"CANDIDATE_QUEUE_CAP",2)
    items=[{**PARENT,"question_id":f"national:fixture:{i}",
            "question":f"Fixture scope {i}?", "entity_id":"adm:48",
            "publication_authorized":False, "review_only":True}
           for i in range(3)]
    with offline():
        assert worker.run_once(items[:2],sandbox_root=tmp_path)["task_count"]==2
        queue=tmp_path/"data/acquisition"/worker.CAND.name
        state=tmp_path/"data/acquisition"/worker.STATE.name
        before=(queue.read_bytes(),state.read_bytes())
        with pytest.raises(ValueError,match="backlog exceeds bounded queue"):
            worker.run_once(items[2:],sandbox_root=tmp_path)
        assert (queue.read_bytes(),state.read_bytes())==before
        # Existing work can still be replayed when the queue is at capacity.
        worker.run_once(items[:1],sandbox_root=tmp_path)
        assert len(worker.load_candidate_queue(queue)["items"])==2


@pytest.mark.usefixtures("model_research_stop")
def test_candidate_byte_limit_never_writes_unreadable_queue(tmp_path,monkeypatch):
    from selfqa_feedback_loop import offline
    from unittest.mock import patch
    item={**PARENT,"question_id":"national:fixture","entity_id":"adm:48",
          "question":"Fixture national queue byte limit?",
          "publication_authorized":False,"review_only":True}
    with offline():
        seeded=worker.run_once([item],sandbox_root=tmp_path)
        assert seeded["task_count"]==1
        queue=tmp_path/"data/acquisition"/worker.CAND.name
        state=tmp_path/"data/acquisition"/worker.STATE.name
        before=(queue.read_bytes(),state.read_bytes())
        monkeypatch.setattr(worker,"CANDIDATE_QUEUE_MAX_BYTES",len(before[0])+32)
        # Force an advisory field to grow without altering the stable identity.
        import official_source_discovery
        with patch.object(official_source_discovery,"reference_leads",
                          return_value=[{"fixture":"x"*1024}]):
            with pytest.raises(ValueError,match="bounded byte limit"):
                worker.run_once([item],sandbox_root=tmp_path)
        assert (queue.read_bytes(),state.read_bytes())==before
        assert len(worker.load_candidate_queue(queue)["items"])==1
