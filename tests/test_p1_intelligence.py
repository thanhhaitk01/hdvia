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
