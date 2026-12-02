"""Regression tests for adaptive independent-source research."""
from adaptive_research_engine import AdaptiveResearchEngine

def test_conflict_followup_excludes_observed_sources_and_families():
    task={"task_id":"t1","entity":"Hue","entity_id":"hue","domain":"GEOGRAPHY","question":"Hue ở đâu?"}
    evidence={
        "status":"CONFLICT",
        "evidence":[
            {"source":"wikipedia","value":"Hue"},
            {"source":"openstreetmap","value":"Hue"},
        ],
        "source_family_names":["wikimedia","osm"],
    }
    followups=AdaptiveResearchEngine().followups(task,evidence,max_questions=3)
    assert followups
    first=followups[0]
    assert first["research_strategy"]=="INDEPENDENT_SOURCE_REQUIRED"
    assert set(first["excluded_sources"])=={"wikipedia","openstreetmap"}
    assert set(first["excluded_source_families"])=={"wikimedia","osm"}
