"""Scope and review hold must survive adaptive question -> research planning."""
import pytest
from adaptive_research_engine import AdaptiveResearchEngine
from research_brain import ResearchBrain, task_identity, tid
from knowledge_claims import requires_curator_review

BASE = {"task_id": "r:parent", "question_id": "q:parent", "entity_id": "poi:1", "entity": "Hội An", "domain": "HISTORY", "question": "Lịch sử?"}

def planned(parent):
    questions = AdaptiveResearchEngine().followups(parent, {"status": "CANDIDATE"}, max_questions=1)
    assert len(questions) == 1
    tasks = ResearchBrain().plan(questions)
    assert len(tasks) == 1
    return tasks[0]

@pytest.mark.parametrize("hold", [
    {"publication_policy": "REVIEW_REQUIRED"},
    {"publication_status": "REVIEW_REQUIRED"},
    {"candidate_id": "poi:1", "identity_resolution_status": "UNRESOLVED"},
    {"curator_approved_for_publication": False},
    {"candidate_status": "HOLD_CONFLICT"},
])
def test_child_keeps_parent_hold(hold):
    parent = dict(BASE, **hold)
    assert requires_curator_review(parent)
    child = planned(parent)
    assert requires_curator_review(child)
    assert child["publication_policy"] == "REVIEW_REQUIRED"
    assert child["curator_approved_for_publication"] is False


def test_new_question_does_not_inherit_publication_approval():
    parent = dict(BASE, candidate_id="poi:1", identity_resolution_status="SAME_ENTITY_CONFIRMED", curator_approved_for_publication=True)
    assert not requires_curator_review(parent)
    child = planned(parent)
    assert child["candidate_id"] == parent["candidate_id"]
    assert child["curator_approved_for_publication"] is False
    assert requires_curator_review(child)


def test_scope_survives_planner():
    child = planned(dict(BASE, topic_id="topic:09", related_entity_id="poi:2", depth_level=3, entity_type="DESTINATION"))
    assert {k:child[k] for k in ("topic_id", "related_entity_id", "depth_level", "entity_type")} == {"topic_id":"topic:09", "related_entity_id":"poi:2", "depth_level":3, "entity_type":"DESTINATION"}
    assert child["parent_task_id"] == "r:parent"
    assert child["parent_question_id"] == "q:parent"


def test_planner_preserves_direct_scope():
    child, = ResearchBrain().plan([dict(BASE, related_entity_id="poi:2", depth_level=3)])
    assert child["related_entity_id"] == "poi:2"
    assert child["depth_level"] == 3


def test_unscoped_parent_remains_unscoped():
    child = planned(BASE)
    assert not requires_curator_review(child)
    assert child["parent_task_id"] == BASE["task_id"]
    assert child["parent_question_id"] == BASE["question_id"]
    assert child == planned(BASE) or child["task_id"] == planned(BASE)["task_id"]


def test_explicit_question_id_is_authoritative():
    assert task_identity(dict(BASE, topic_id="topic:09")) == tid(BASE["question_id"])


def test_fallback_identity_distinguishes_topic_and_related_entity():
    q = {k:v for k,v in BASE.items() if k != "question_id"}
    assert task_identity(dict(q, topic_id="topic:09")) != task_identity(dict(q, topic_id="topic:10"))
    assert task_identity(dict(q, related_entity_id="poi:2")) != task_identity(dict(q, related_entity_id="poi:3"))
    assert task_identity(q) != task_identity(dict(q, topic_id="topic:09"))


def test_legacy_fallback_identity_stable():
    import hashlib, json
    q = {k:v for k,v in BASE.items() if k != "question_id"}
    payload = json.dumps(["poi:1", "HISTORY", "lịch sử?"], ensure_ascii=False, separators=(",", ":"))
    assert task_identity(q) == "r:" + hashlib.sha256(payload.encode()).hexdigest()[:20]


def test_national_followup_keeps_root_review_hold():
    parent = dict(BASE, question_id="national:fixture", topic_id="topic:09",
                  entity_id="adm:48", publication_policy="REVIEW_REQUIRED",
                  execution_authorized=False, source_read_authorized=False)
    child = planned(parent)
    for item in (child, planned(child)):
        assert item["national_scope_id"] == parent["question_id"]
        assert item["review_only"] is True
        assert item["execution_authorized"] is False
        assert item["source_read_authorized"] is False
        assert requires_curator_review(item)


def test_research_planner_does_not_consume_beyond_limit():
    def questions():
        yield dict(BASE, question_id="q:first", status="OPEN")
        raise AssertionError("Planner consumed beyond cap")
    assert len(ResearchBrain().plan(questions(), max_tasks=1)) == 1


def test_completed_tasks_do_not_starve_new_research(tmp_path):
    from research_completion_ledger import ResearchCompletionLedger
    brain = ResearchBrain()
    ledger = ResearchCompletionLedger(tmp_path)
    questions = [dict(BASE, question_id=f"q:fixture:{i}", question=f"Fixture {i}",
                      status="OPEN", domain="HISTORY") for i in range(5)]
    for task in brain.plan(questions[:3]):
        ledger.mark(task, {"decision": "DONE"}, {"status": "VERIFIED"})
    skipped = []
    def skip(task):
        if ledger.is_completed(task):
            skipped.append(task["question_id"])
            return True
        return False
    def stream():
        yield from questions
        raise AssertionError("Planner read beyond pending quota")
    pending = brain.plan(stream(), max_tasks=2, skip_task=skip)
    assert [task["question_id"] for task in pending] == ["q:fixture:3", "q:fixture:4"]
    assert skipped == ["q:fixture:0", "q:fixture:1", "q:fixture:2"]


def test_candidate_completion_explicitly_preserves_curator_hold():
    from research_result_evaluator import ResearchResultEvaluator
    result = ResearchResultEvaluator().evaluate({}, {"status": "CANDIDATE_REVIEW"}, [])
    assert result["decision"] == "DONE"  # bounded acquisition finished
    assert result["awaiting_curator_review"] is True
    assert result["publication_authorized"] is False


def test_adaptive_generations_stop_without_changing_thematic_depth():
    from adaptive_research_engine import MAX_ADAPTIVE_GENERATION
    parent = dict(BASE, depth_level=3, topic_id="topic:09",
                  question_id="national:fixture", publication_policy="REVIEW_REQUIRED")
    engine = AdaptiveResearchEngine()
    for generation in range(1, MAX_ADAPTIVE_GENERATION+1):
        child, = ResearchBrain().plan(engine.followups(parent, {"status":"CANDIDATE"},max_questions=1))
        assert child["adaptive_generation"] == generation
        assert child["depth_level"] == 3
        assert child["question"] != parent["question"]
        assert child["national_scope_id"] == "national:fixture"
        assert child["review_only"] and not child["execution_authorized"]
        parent = child
    assert engine.followups(parent, {"status":"CANDIDATE"}) == []
    assert engine.followups(parent, {"status":"CONFLICT"}) == []


@pytest.mark.usefixtures("model_research_stop")
def test_adaptive_generation_survives_ordinary_worker_replay(tmp_path,monkeypatch):
    import continuous_learning_worker as worker
    monkeypatch.setattr(worker,"BASE",tmp_path)
    monkeypatch.setattr(worker,"STATE",tmp_path/"state.json")
    monkeypatch.setattr(worker,"CAND",tmp_path/"candidates.json")
    parent = planned(BASE)
    result = worker.run_once([parent])
    assert result["task_count"] == 1
    child, = result["tasks"]
    assert child["adaptive_generation"] == 1
    assert ResearchBrain().plan([child])[0]["adaptive_generation"] == 1


def test_legacy_adaptive_child_does_not_reset_generation():
    parent = dict(BASE, parent_task_id="r:older", reason="VALIDATION_CANDIDATE")
    child = planned(parent)
    assert child["adaptive_generation"] == 2
    assert AdaptiveResearchEngine().followups(child, {"status":"UNVERIFIED"}) == []
    assert AdaptiveResearchEngine().followups(dict(BASE,adaptive_generation="invalid"), {"status":"UNVERIFIED"}) == []
