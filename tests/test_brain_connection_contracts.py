"""Rehearse real orchestrator boundaries on an isolated empty runtime."""
from copy import deepcopy
from unittest.mock import patch
from intelligence_orchestrator import IntelligenceOrchestrator
from selfqa_feedback_loop import offline

def test_cns_keeps_distinct_resolver_identity_across_specialists(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)
    entities = [{"name": "Điểm mẫu", "entity_id": "qa:a", "entity_type": "PLACE"},
                {"name": "Điểm mẫu", "entity_id": "qa:b", "entity_type": "PLACE"}]
    before = deepcopy(entities)
    with offline():
        plan = orch.plan_user_query("Lịch sử", entities)
        unresolved = orch.plan_user_query("Chưa rõ")
    for key in ("context_profiles", "capability_plans", "temporal_profiles", "specialist_dispatch"):
        assert [row["entity_id"] for row in plan[key]] == ["qa:a", "qa:b"]
        assert all("entity_id" not in row for row in unresolved[key])
    assert entities == before

def test_research_cycle_preserves_iterators_and_upstream_rows(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)
    entities = [{"name": "Điểm A", "entity_id": "qa:a", "entity_type": "PLACE"},
                {"name": "Điểm B", "entity_id": "qa:b", "entity_type": "PLACE"}]
    before = deepcopy(entities)
    observed = []
    def generate(entity, *, existing_questions, limit):
        observed.append(tuple(existing_questions))
        return []
    with offline(), patch.object(orch.questions, "generate", side_effect=generate), patch.object(
            orch.depth, "related_entity_questions", return_value=[]):
        result = orch.build_cycle(iter(entities), existing_questions=iter(["already checked"]), max_tasks=2)
    assert observed == [("already checked",), ("already checked",)]
    for key in ("context_profiles","capability_profiles","temporal_profiles"):
        assert [row["entity_id"] for row in result[key]]==["qa:a","qa:b"]
    assert result["research"]["queued"] == 0
    assert entities == before


def test_relationship_planning_keeps_exact_endpoints_in_both_routes(tmp_path):
    orch=IntelligenceOrchestrator(tmp_path)
    subjects=[{"name":"Điểm mẫu","entity_id":"qa:a","entity_type":"FOOD"},
              {"name":"Điểm mẫu","entity_id":"qa:b","entity_type":"RESTAURANT"}]
    before=deepcopy(subjects)
    with offline(), patch.object(orch.questions,"generate",return_value=[]), patch.object(
            orch.depth,"related_entity_questions",return_value=[]):
        request=orch.plan_user_query("Ẩm thực",subjects)
        cycle=orch.build_cycle(iter(subjects),max_tasks=2)
    for result in (request,cycle):
        edges=result["relationships"]["edges"]
        assert len(edges)==1
        assert edges[0]["source_entity_id"]=="qa:a"
        assert edges[0]["target_entity_id"]=="qa:b"
        assert edges[0]["source"]==edges[0]["target"]=="Điểm mẫu"
    assert subjects==before
    same=orch.relationships.infer([{"name":"A","entity_id":"qa:a","entity_type":"FOOD"},
                                  {"name":"B","entity_id":"qa:a","entity_type":"RESTAURANT"}])
    assert same["edges"]==[]



def test_cns_intent_roles_are_shared_without_cross_entity_dispatch(tmp_path):
    orch=IntelligenceOrchestrator(tmp_path)
    subjects=[{"name":"Điểm mẫu","entity_id":"qa:a","entity_type":"PLACE"},
              {"name":"Điểm mẫu","entity_id":"qa:b","entity_type":"PLACE"}]
    before=deepcopy(subjects)
    with offline():
        direct=orch.plan_user_query("QA",subjects,primary_intent="GUIDE_SCRIPT",
            intents=iter(["HISTORY","GUIDE_SCRIPT","WEATHER"]))
        normal=orch.begin_user_request("QA",iter(subjects),primary_intent="GUIDE_SCRIPT",
            intents=iter(["HISTORY","GUIDE_SCRIPT","WEATHER"]))
    assert normal["request_route"]==direct["request_route"]
    assert normal["intent_review"]==direct["intent_review"]
    roles=normal["intent_review"]
    assert roles["intents"]==["GUIDE_SCRIPT","HISTORY","WEATHER"]
    assert {"GuideNarration","LanguageReview","AnswerEvaluation","HistoricalContextEngine",
            "LiveWeather","Risk/PlanB"}<=set(roles["roles"])
    assert roles["roles"].count("EvidenceEngine")==1
    assert roles["scope"]=="REQUEST_LEVEL_ONLY"
    assert not roles["dispatch_authorized"] and not roles["external_calls_authorized"]
    assert [r["entity_id"] for r in normal["specialist_dispatch"]]==["qa:a","qa:b"]
    assert all("LiveWeather" not in r["specialists"] for r in normal["specialist_dispatch"])
    assert subjects==before
    with offline(),patch.object(orch,"plan_user_query",side_effect=RuntimeError("fixture")):
        degraded=orch.begin_user_request("QA",subjects,primary_intent="GUIDE_SCRIPT",intents=["HISTORY"])
    assert degraded["stage"]=="CNS_DEGRADED"
    assert "GuideNarration" in degraded["intent_review"]["roles"]
    assert not degraded["intent_review"]["dispatch_authorized"]



def test_cns_weather_is_requested_not_merely_applicable(tmp_path):
    orch=IntelligenceOrchestrator(tmp_path)
    subjects=[{"name":"Điểm mẫu","entity_id":"qa:a","entity_type":"PLACE",
               "question":"Lịch sử điểm mẫu"},
              {"name":"Điểm khác","entity_id":"qa:b","entity_type":"PLACE",
               "question":"Dự báo mưa ở điểm khác"},
              {"name":"Món mẫu","entity_id":"qa:c","entity_type":"FOOD",
               "question":"Mưa ở đâu?"}]
    with offline():
        result=orch.begin_user_request("Lịch sử và thời tiết",subjects,
                      primary_intent="HISTORY",intents=["WEATHER"])
    dispatch={r["entity_id"]:r["specialists"] for r in result["specialist_dispatch"]}
    assert "HistoricalContextEngine" in dispatch["qa:a"]
    assert "LiveWeather" not in dispatch["qa:a"]
    assert "LiveWeather" in dispatch["qa:b"] and "Risk/PlanB" in dispatch["qa:b"]
    assert "LiveWeather" not in dispatch["qa:c"]
    assert "LiveWeather" in result["intent_review"]["roles"]
    assert not result["intent_review"]["dispatch_authorized"]
