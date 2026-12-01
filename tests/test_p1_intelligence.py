from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def test_journey_template_has_valid_title_block_and_csrf_fallback():
    t=(ROOT/"templates/journey.html").read_text(encoding="utf-8")
    assert "{% block title %}Hành Trình AI – HDVIA{% endblock %}" in t
    assert t.index("{% block content %}") > t.index("{% block title %}")
    app=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "name='csrf_token' value='{{ csrf_token() }}'" in app


def test_admin_guide_has_csrf():
    t=(ROOT/"templates/admin_guide.html").read_text(encoding="utf-8")
    assert 'name="csrf_token"' in t


def test_openapi_catalog_points_to_implemented_journey_api():
    t=(ROOT/"open_api.py").read_text(encoding="utf-8")
    assert '"/api/v1/journey/analyze":"POST"' in t
    assert '"/api/v1/openapi/journey/analyze":"POST"' not in t


def test_experience_memory_closes_outcome_to_retrieval(tmp_path, monkeypatch):
    import hdv_experience_memory as m
    monkeypatch.setattr(m, "MEMORY_FILE", str(tmp_path/"experience_memory.jsonl"))
    m.record_experience_outcome(object_type="ATTRACTION", weather={"max_rain_probability":80},
        guest_profile={"elderly":True}, operational={"crowd_level":"HIGH"},
        outcome="Đoàn phải rút ngắn điểm ngoài trời.", lesson="Mưa cao và đông khách nên chuẩn bị điểm trong nhà trước.",
        actions=["Đảo thứ tự"], confidence=.9)
    rows=m.retrieve_experience_lessons(object_type="ATTRACTION", weather={"max_rain_probability":82},
        guest_profile={"elderly":True}, operational={"crowd_level":"HIGH"})
    assert rows and rows[0]["lesson"].startswith("Mưa cao")


def test_final_quality_gate_blocks_severe_risk_without_safety_first():
    from self_evaluation_engine import SelfEvaluationEngine
    r=SelfEvaluationEngine().final_quality_gate(result={"evidence":{"sources":["a"]}},
        decision={"action":"VERIFY"}, planning={"risks":["SEVERE_STORM"]})
    assert r["passed"] is False
    assert r["final_action"]=="SAFETY_FIRST"


def test_agent_has_decision_tools():
    from agent import ToolRegistry, HDVIAAgent
    reg=ToolRegistry()
    reg.register("journey.summary", lambda journey=None: {})
    reg.register("weather.summary", lambda journey=None: {})
    reg.register("risk.summary", lambda journey=None: {"severe":False,"count":0})
    reg.register("route.plan_b", lambda journey=None: {"plan_b":[]})
    reg.register("knowledge.summary", lambda journey=None: {"count":1})
    result=HDVIAAgent(reg).inspect_tour(user={"role":"GUIDE"},journey={},data_context={})
    assert set(["risk.summary","route.plan_b","knowledge.summary"]).issubset(set(result["trace"]))


def test_travel_brain_executes_final_safety_decision_and_concrete_plan_b():
    from travel_intelligence_brain import build_travel_brain

    result=build_travel_brain(
        "Điểm ngoài trời",
        query="phân tích hành trình nếu mưa",
        weather=[
            {"rain":85,"wind_kmh":35,"tmax":34,"weather_code":95},
        ],
        profile={
            "confidence":"VERIFIED",
            "sources":["source-a","source-b"],
            "operational":{
                "time_remaining_minutes":180,
                "travel_minutes":10,
                "visit_minutes":40,
                "buffer_minutes":10,
                "current_name":"Điểm ngoài trời",
                "alternatives":[
                    {"name":"Điểm ngoài trời","travel_minutes":5,"visit_minutes":40,"priority":3,
                     "indoor":False,"rain_probability":85},
                    {"name":"Bảo tàng Huế","travel_minutes":15,"visit_minutes":45,"priority":2,
                     "indoor":True,"rain_probability":20},
                ],
            },
        },
    )
    assert result["intelligence_core"]["decision"]["action"]=="SAFETY_FIRST"
    assert result["intelligence_core"]["self_evaluation"]["final_gate"]["passed"] is True
    selected=result["route_time_decision"]["plan_b_selection"]["alternative"]
    assert selected["name"]=="Bảo tàng Huế"


def test_hdvia21_fusion_consumes_real_enrichment():
    from hdvia2_intelligence import build_hdvia2_intelligence

    result=build_hdvia2_intelligence(ROOT).analyze({
        "itinerary":[{"name":"Đà Nẵng"},{"name":"Hội An"},{"name":"Huế"}],
        "enrichment_results":{
            "weather":{"Đà Nẵng":{"rain_probability":20}},
            "route":{"total_minutes":180},
            "knowledge":[{"claim":"Huế có giá trị lịch sử"}],
            "media":[{"name":"Huế","url":"https://example.invalid/hue.jpg"}],
        },
    })
    assert result["ok"] is True
    assert result["answer"]["itinerary_points"]==["Đà Nẵng","Hội An","Huế"]
    assert result["answer"]["enrichment"]["weather"]
    assert result["answer"]["enrichment"]["route"]
    assert result["answer"]["enrichment"]["knowledge"]
    assert result["answer"]["enrichment"]["media"]
    assert result["next_actions"]==[]


def test_verified_knowledge_sync_materializes_all_downstream_targets(tmp_path):
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine

    event_bus=KnowledgeEventBus(tmp_path)
    event_bus.publish(
        "KNOWLEDGE_VERIFIED",
        {
            "knowledge_id":"k:test-p0-5",
            "entity":"Huế",
            "domain":"history",
            "value":"Huế là một trung tâm lịch sử và văn hóa của Việt Nam.",
            "status":"VERIFIED",
            "confidence":0.92,
            "sources":["source-a","source-b"],
        },
    )
    result=KnowledgeSyncEngine(tmp_path).sync()
    assert result["propagated"]==1
    for target in ("knowledge_graph","rag","journey","media","conversation"):
        path=tmp_path/"data"/"warehouse"/"downstream_indexes"/(target+"_knowledge.jsonl")
        assert path.exists()
        assert "k:test-p0-5" in path.read_text(encoding="utf-8")
    receipt=tmp_path/"data"/"warehouse"/"downstream_propagation_receipts.jsonl"
    assert receipt.exists()
    assert '"status": "PROPAGATED"' in receipt.read_text(encoding="utf-8")


def test_final_quality_gate_recognizes_severe_weather_label():
    from self_evaluation_engine import SelfEvaluationEngine
    r=SelfEvaluationEngine().final_quality_gate(
        result={"evidence":{"sources":["weather-official"]}},
        decision={"action":"VERIFY"},
        planning={"risks":["SEVERE_WEATHER"]},
    )
    assert r["passed"] is False
    assert r["final_action"]=="SAFETY_FIRST"


def test_route_decision_exposes_bounded_itinerary_ordering():
    from guide_route_decision import evaluate_route_time
    result=evaluate_route_time(
        "HERITAGE_SITE",
        operational={
            "time_remaining_minutes":180,
            "itinerary_stops":[
                {"name":"A","priority":1,"visit_minutes":20,"travel_to":{"B":50,"C":10}},
                {"name":"B","priority":1,"visit_minutes":20,"travel_to":{"A":50,"C":50}},
                {"name":"C","priority":3,"visit_minutes":20,"travel_to":{"A":10,"B":50}},
            ],
        },
    )
    ordering=result["route_ordering"]
    assert ordering["status"]=="OPTIMIZED"
    assert ordering["order"]
    assert ordering["within_time"] is True


def test_route_optimizer_does_not_treat_missing_legs_as_zero():
    from guide_route_decision import optimize_stop_order
    result=optimize_stop_order([
        {"name":"A","priority":1,"visit_minutes":20,"travel_to":{"B":10}},
        {"name":"B","priority":1,"visit_minutes":20,"travel_to":{"A":10}},
        {"name":"C","priority":5,"visit_minutes":20},
    ])
    assert result["status"]=="ROUTE_DATA_INCOMPLETE"
    assert result["within_time"] is False


def test_experience_memory_identity_ignores_unrelated_operational_fields_and_zero_limit():
    from hdv_experience_memory import record_experience_outcome, retrieve_experience_lessons
    base={"crowd_level":"HIGH","time_remaining_minutes":120,"current_name":"A"}
    a=record_experience_outcome(
        object_type="ATTRACTION", weather={"max_rain_probability":80},
        guest_profile={"elderly":True}, operational=base,
        outcome="Đổi điểm", lesson="Chuẩn bị điểm trong nhà", confidence=.8)
    b=record_experience_outcome(
        object_type="ATTRACTION", weather={"max_rain_probability":80},
        guest_profile={"elderly":True}, operational={**base,"current_name":"B","buffer_minutes":30},
        outcome="Đổi điểm", lesson="Chuẩn bị điểm trong nhà", confidence=.8)
    assert a["memory_id"] == b["memory_id"]
    assert retrieve_experience_lessons(object_type="ATTRACTION", weather={"max_rain_probability":80},
        guest_profile={"elderly":True}, operational={"crowd_level":"HIGH"}, limit=0) == []


def test_copilot_and_agent_use_severe_risk_prefixes():
    from copilot import CopilotEngine
    c=CopilotEngine().compose(user={"role":"GUIDE"}, journey={"risk_levels":["SEVERE_WEATHER"]})
    assert c["decision"]=="SAFETY_FIRST"

    from agent import ToolRegistry, HDVIAAgent
    reg=ToolRegistry()
    reg.register("journey.summary", lambda journey=None: {})
    reg.register("weather.summary", lambda journey=None: {})
    reg.register("risk.summary", lambda journey=None: {"severe":False,"risk_levels":["CRITICAL_FLOOD"]})
    reg.register("route.plan_b", lambda journey=None: {"plan_b":[]})
    reg.register("knowledge.summary", lambda journey=None: {"count":1})
    a=HDVIAAgent(reg).inspect_tour(user={"role":"GUIDE"},journey={})
    assert a["decision"]=="SAFETY_FIRST"
    assert "safety_first" in a["actions"]


def test_route_optimizer_accepts_reverse_direction_pairwise_data():
    from guide_route_decision import optimize_stop_order
    result=optimize_stop_order([
        {"name":"A","priority":2,"visit_minutes":20},
        {"name":"B","priority":1,"visit_minutes":20,"travel_from":{"A":15}},
    ])
    assert result["status"]=="OPTIMIZED"
    assert result["total_minutes"]==55.0
    assert result["within_time"] is True
