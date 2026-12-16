"""Verify actual request/evaluation/research handoffs without network or facts."""
from unittest.mock import patch
from intelligence_orchestrator import IntelligenceOrchestrator, request_route
from knowledge_depth_engine import KnowledgeDepthEngine
from knowledge_recognition import recognize
from research_brain import ResearchBrain, task_identity
from selfqa_feedback_loop import offline

def fixture():
    rec=recognize("Lịch sử Mỹ Sơn")
    subject=next(e for e in rec["entities"] if e["entity_id"]=="dst:my-son")
    payload={"answer":"Chưa đủ thông tin", "data_status":"UNKNOWN","places":[subject],
             "cognition":{"action":"LOOKUP","total":1,"complete":False,"fulfilled":0,
                          "coverage":[{"entity_id":subject["entity_id"],"topic_id":"topic:09","status":"MISSING"}]}}
    return subject,payload

def test_request_uses_one_policy_even_if_planner_fails(tmp_path):
    orch=IntelligenceOrchestrator(tmp_path)
    with patch.object(orch,"plan_user_query",side_effect=RuntimeError("fixture")):
        cns=orch.begin_user_request("fixture",[],primary_intent="HISTORY",intents=["WEATHER"])
    assert cns["stage"]=="CNS_DEGRADED"
    assert cns["request_route"]==request_route("HISTORY",["WEATHER"])

def test_actual_evaluation_handoff_is_held_and_does_not_store_raw_query(tmp_path):
    subject,payload=fixture()
    orch=IntelligenceOrchestrator(tmp_path)
    with offline():
        audit=orch.finalize_user_answer({},"Lịch sử Mỹ Sơn", "HISTORY",[],[subject],payload)["cognitive_control"]
    receipt=audit["research_feedback"]
    assert receipt["candidate_count"]==1 and receipt["retained_count"]==0
    assert receipt["state"]=="REVIEW_PLAN_ONLY"
    assert not receipt["execution_authorized"] and not receipt["publication_authorized"]
    assert not orch.memory.data["tasks"]

def test_duplicate_scope_and_unknown_subject_do_not_create_task():
    subject,payload=fixture()
    row={"entity_id":subject["entity_id"],"topic_id":"topic:09","state":"MISSING"}
    typed={"action":"LOOKUP","matrix":[row]}
    brain=ResearchBrain()
    tasks=brain.answer_gap_questions(typed,{},[subject])
    assert len(tasks)==1
    assert tasks[0]["required_claim_scopes"]==[{"entity_id":subject["entity_id"],"topic_id":"topic:09"}]
    assert tasks[0]["execution_authorized"] is False
    assert task_identity(tasks[0])==task_identity(brain.answer_gap_questions(typed,{},[subject])[0])
    assert not brain.answer_gap_questions({**typed,"matrix":[row,row]}, {}, [subject])
    assert not brain.answer_gap_questions(typed,{},[{**subject,"name":"unregistered private name"}])
    assert not brain.answer_gap_questions(typed,{"focus_mismatch":True},[subject])

def test_related_question_identity_survives_same_name():
    brain=KnowledgeDepthEngine()
    a=brain.related_entity_questions({"name":"Fixture","entity_id":"qa:a"})
    b=brain.related_entity_questions({"name":"Fixture","entity_id":"qa:b"})
    assert all(row["entity_id"]=="qa:a" for row in a)
    assert not set(map(task_identity,a)) & set(map(task_identity,b))


def test_invalid_second_feedback_task_prevents_all_writes(tmp_path, monkeypatch):
    from unittest.mock import Mock
    orch=IntelligenceOrchestrator(tmp_path)
    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    monkeypatch.setattr(orch.memory,"_shared",Mock())
    monkeypatch.setattr(orch.memory,"remember_task",Mock())
    monkeypatch.setattr(orch.research,"answer_gap_questions",lambda *a:[{},{}])
    safe={"task_id":"qa:one","review_only":True,"execution_authorized":False,
          "source_read_authorized":False,"publication_authorized":False,
          "curator_approved_for_publication":False}
    import pytest
    for invalid in ({**safe,"task_id":"qa:two","execution_authorized":True},dict(safe)):
        monkeypatch.setattr(orch.research,"plan",lambda *a,**k:[safe,invalid])
        with pytest.raises(ValueError):
            orch.answer_feedback({}, {}, [], retain=True)
        orch.memory.remember_task.assert_not_called()
