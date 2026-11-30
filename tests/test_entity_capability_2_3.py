from entity_capability_engine import EntityCapabilityEngine
from data_applicability_engine import DataApplicabilityEngine

def test_historical_person_weather_is_not_applicable():
    e=EntityCapabilityEngine().plan("Nguyễn Du","thời tiết Nguyễn Du thế nào?")
    assert e["entity_type"]=="HISTORICAL_PERSON"
    assert e["field_status"]["WEATHER"]=="NOT_APPLICABLE"

def test_historical_site_weather_is_live():
    e=EntityCapabilityEngine().plan("Đền thờ Nguyễn Du","thời tiết 7 ngày tới ở đây thế nào?")
    assert e["entity_type"]=="HISTORICAL_SITE"
    assert e["field_status"]["WEATHER"]=="LIVE_REQUIRED"
    assert e["field_status"]["FORECAST_7D"]=="LIVE_REQUIRED"

def test_unknown_is_distinct_from_not_applicable():
    e=EntityCapabilityEngine().plan("Đền thờ Nguyễn Du","đơn vị quản lý là ai?")
    a=DataApplicabilityEngine().annotate(e,{})
    assert a["fields"]["MANAGEMENT"] in {"AVAILABLE_OR_RESEARCH","UNKNOWN"}
    assert "MANAGEMENT" not in a["not_applicable"]

def test_orchestrator_exposes_capability_plan(tmp_path):
    from intelligence_orchestrator import IntelligenceOrchestrator
    o=IntelligenceOrchestrator(tmp_path)
    c=o.build_cycle([{"entity":"Nguyễn Du","entity_type":"HISTORICAL_PERSON"}],max_tasks=2)
    assert c["capability_profiles"][0]["entity_type"]=="HISTORICAL_PERSON"
    assert c["loop"]["current"].startswith("DISCOVER→ENTITY→CAPABILITY")
