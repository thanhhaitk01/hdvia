from intelligence_core import IntelligenceCore

def test_core_temporal_question():
    r=IntelligenceCore().run("Đà Nẵng hôm nay có mưa không?", {"guide_context":{},"weather_signals":{"max_rain_probability":75,"max_wind_kmh":12,"severe_weather_codes":[]},"evidence":{"sources":["weather"],"confidence":"HIGH"},"source_conflicts":{"conflicts":[]},"knowledge_gaps":[],"guide_brief":"Có dữ liệu thời tiết."})
    assert "TEMPORAL" in r["reasoning"]["intents"]
    assert r["planning"]["decision"]=="ADJUST"
    assert r["decision"]["action"] in {"ADJUST_PLAN","ANSWER"}

def test_core_conflict_verification():
    r=IntelligenceCore().run("Lịch sử địa điểm", {"guide_context":{},"weather_signals":{},"evidence":{"sources":["a"],"confidence":"HIGH"},"source_conflicts":{"conflicts":[{"x":1}]},"knowledge_gaps":[],"guide_brief":"Thông tin có nguồn."})
    assert r["decision"]["action"]=="VERIFY"

def test_core_learning_loop_and_memory():
    c=IntelligenceCore(); r=c.run("Nhà hàng cho đoàn 40 người", {"guide_context":{},"weather_signals":{},"evidence":{"sources":[],"confidence":"LOW"},"source_conflicts":{"conflicts":[]},"knowledge_gaps":[],"guide_brief":""}, place="Đà Nẵng")
    assert r["adaptive_memory"]["query_pattern"]
    assert r["knowledge_gap_queue"]
    assert "OBSERVE" in r["self_improvement_loop"]["step"]
