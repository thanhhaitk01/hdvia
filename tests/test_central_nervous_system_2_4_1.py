from intelligence_orchestrator import IntelligenceOrchestrator


def test_cns_routes_ba_na_weather_to_live_specialists(tmp_path):
    o = IntelligenceOrchestrator(tmp_path)
    r = o.plan_user_query("Hôm nay Bà Nà có mưa không?", [{"entity": "Bà Nà", "question": "Hôm nay Bà Nà có mưa không?"}])
    assert r["mandatory"] is True
    assert r["context_profiles"][0]["entity_type"] == "TOURISM_COMPLEX"
    assert "LiveWeather" in r["specialist_dispatch"][0]["specialists"]
    assert "Risk/PlanB" in r["specialist_dispatch"][0]["specialists"]


def test_cns_routes_food_query_across_specialists(tmp_path):
    o = IntelligenceOrchestrator(tmp_path)
    r = o.plan_user_query("Tôi muốn ăn mì Quảng ở tại Sài Gòn thì ăn ở đâu?")
    specialists = r["specialist_dispatch"][0]["specialists"]
    assert "EntityContextEngine" in specialists
    assert "KnowledgeIntelligence" in specialists
    assert "Route/Distance" in specialists
    assert "MediaIntelligence" in specialists
    assert "EvidenceEngine" in specialists
    assert r["stage"].startswith("DISCOVER→ENTITY→CONTEXT→CAPABILITY→ROUTING")


def test_cns_is_pure_and_does_not_publish_memory(tmp_path):
    o = IntelligenceOrchestrator(tmp_path)
    before = sorted(tmp_path.rglob("*"))
    o.plan_user_query("Nguyễn Du là ai?")
    after = sorted(tmp_path.rglob("*"))
    assert before == after
