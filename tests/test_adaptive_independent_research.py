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


def test_history_wikidata_is_detail_enrichment_not_independent_corroboration():
    task = {
        "task_id": "history-1",
        "entity": "Di tích Huế",
        "entity_id": "hue-site",
        "domain": "HISTORY",
        "question": "Lịch sử di tích này như thế nào?",
    }
    validation = {
        "status": "UNVERIFIED",
        "evidence": [{"source": "wikipedia"}],
        "source_family_names": ["wikimedia"],
    }

    followup = AdaptiveResearchEngine().followups(task, validation, max_questions=1)[0]

    assert followup["preferred_source"] == "wikidata"
    assert followup["preferred_source_family"] == "wikimedia"
    assert followup["research_strategy"] == "CLAIM_DETAIL_CHECK"
    assert followup["excluded_sources"] == ["wikipedia"]
    assert followup["excluded_source_families"] == []
    assert "không tính là xác minh độc lập" in followup["question"]


def test_history_wikidata_detail_check_can_run_without_becoming_independent():
    from source_research_engine import SourceResearchEngine

    task = {
        "task_id": "history-2",
        "entity": "Di tích Huế",
        "domain": "HISTORY",
        "question": "Lịch sử di tích này — bổ sung dữ kiện có cấu trúc",
        "research_strategy": "CLAIM_DETAIL_CHECK",
        "preferred_source": "wikidata",
        "preferred_source_family": "wikimedia",
        "excluded_sources": ["wikipedia"],
        "excluded_source_families": [],
    }
    collector = SourceResearchEngine()
    calls = []
    collector.connector_manager.can_collect = lambda source: True
    collector._call = lambda source, entity, question, task: (
        calls.append(source) or {"ok": True, "data": {"title": "structured detail"}}
    )

    result = collector.collect(task, limit=1)

    assert calls == ["wikidata"]
    assert result["observation_count"] == 1
