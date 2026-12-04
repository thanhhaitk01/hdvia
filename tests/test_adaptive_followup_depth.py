"""Regression tests for validation-state-aware adaptive follow-up depth."""
from adaptive_research_engine import AdaptiveResearchEngine

def test_conflict_generates_only_independent_followup():
    task={"task_id":"t1","entity":"Hue","domain":"GEOGRAPHY","question":"Hue ở đâu?"}
    evidence={"status":"CONFLICT","evidence":[{"source":"wikipedia"},{"source":"openstreetmap"}],"source_family_names":["wikimedia","osm"]}
    out=AdaptiveResearchEngine().followups(task,evidence,max_questions=3)
    assert len(out)==1
    assert out[0]["research_strategy"]=="INDEPENDENT_SOURCE_REQUIRED"
    assert out[0]["followup_priority"]==1

def test_candidate_generates_independent_then_detail_followup():
    task={"task_id":"t2","entity":"Hue","domain":"GEOGRAPHY","question":"Hue ở đâu?"}
    evidence={"status":"CANDIDATE","evidence":[{"source":"wikipedia"}],"source_family_names":["wikimedia"]}
    out=AdaptiveResearchEngine().followups(task,evidence,max_questions=3)
    assert len(out)==2
    assert [x["research_strategy"] for x in out]==["INDEPENDENT_SOURCE_REQUIRED","CLAIM_DETAIL_CHECK"]
    assert out[0]["excluded_sources"]==["wikipedia"]
    assert out[0]["excluded_source_families"]==["wikimedia"]
    assert out[1]["excluded_sources"]==["wikipedia"]
    assert out[1]["excluded_source_families"]==["wikimedia"]
    assert "Hue ở đâu?" in out[0]["question"]

def test_geography_followup_targets_atomic_claim_fields():
    from adaptive_research_engine import AdaptiveResearchEngine

    task = {
        "task_id": "t-geo",
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "question": "Hue ở đâu?",
    }
    validation = {
        "status": "UNVERIFIED",
        "evidence": [],
        "source_family_names": [],
    }
    followups = AdaptiveResearchEngine().followups(task, validation, max_questions=3)
    assert len(followups) == 1
    assert followups[0]["preferred_source"] == "open_meteo_geocoding"
    assert followups[0]["preferred_source_family"] == "open_meteo"
    assert followups[0]["preferred_claim_fields"] == ["name"]
    assert "Hue ở đâu?" in followups[0]["question"]


def test_unverified_without_evidence_generates_one_discovery_followup():
    task={"task_id":"t3","entity":"Hue","domain":"GEOGRAPHY","question":"Hue ở đâu?"}
    evidence={"status":"UNVERIFIED","evidence":[],"source_family_names":[]}
    out=AdaptiveResearchEngine().followups(task,evidence,max_questions=3)
    assert len(out)==1
    assert out[0]["research_strategy"]=="INDEPENDENT_SOURCE_REQUIRED"


def test_candidate_followup_targets_missing_independent_evidence_dimension():
    task={"task_id":"t4","entity":"Hue","domain":"GEOGRAPHY","question":"Hue ở đâu?"}
    evidence={"status":"CANDIDATE","evidence":[{"source":"wikipedia"}],"source_family_names":["wikimedia"]}
    out=AdaptiveResearchEngine().followups(task,evidence,max_questions=2)
    assert "OpenStreetMap" in out[0]["question"]
    assert "Hue ở đâu?" in out[0]["question"]


def test_unverified_with_existing_evidence_uses_one_corroboration_followup():
    task={"task_id":"t5","entity":"Hue","domain":"GEOGRAPHY","question":"Hue ở đâu?"}
    evidence={
        "status":"UNVERIFIED",
        "evidence":[{"source":"wikipedia"}],
        "source_family_names":["wikimedia"],
    }
    out=AdaptiveResearchEngine().followups(task,evidence,max_questions=3)
    assert len(out) == 1
    assert out[0]["research_strategy"] == "INDEPENDENT_SOURCE_REQUIRED"


def test_adaptive_followup_preserves_root_question_without_recursive_suffix():
    from adaptive_research_engine import AdaptiveResearchEngine

    task = {
        "task_id": "t-root",
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "question": "Hue ở đâu? — hãy đối chiếu bằng OpenStreetMap về tên và vị trí của địa điểm này",
        "root_question": "Hue ở đâu?",
    }
    validation = {
        "status": "UNVERIFIED",
        "evidence": [],
        "source_family_names": [],
    }
    followups = AdaptiveResearchEngine().followups(task, validation, max_questions=1)
    assert followups
    assert followups[0]["root_question"] == "Hue ở đâu?"
    assert followups[0]["question"].count("Hue ở đâu?") == 1


def test_conflict_followup_targets_conflicting_field_without_exhausting_sources():
    task = {"task_id":"t6","entity":"Hue","domain":"GEOGRAPHY","question":"Hue ở đâu?"}
    evidence = {
        "status":"CONFLICT",
        "evidence":[
            {"source":"wikipedia","claim_field":"name","claim_value":"Huế"},
            {"source":"openstreetmap","claim_field":"name","claim_value":"Đà Nẵng"},
            {"source":"open_meteo_geocoding","claim_field":"name","claim_value":"Hue"},
        ],
        "source_family_names":["wikimedia","osm","open_meteo"],
        "conflict_details":[{
            "claim_key":"Hue|where",
            "claim_field":"name",
            "source_families":["wikimedia","osm","open_meteo"],
        }],
    }
    out = AdaptiveResearchEngine().followups(task,evidence,max_questions=1)
    assert len(out) == 1
    assert out[0]["preferred_claim_fields"] == ["name"]
    assert out[0]["research_strategy"] == "CLAIM_DETAIL_CHECK"
    assert out[0]["excluded_sources"] == []
    assert out[0]["excluded_source_families"] == []


def test_conflict_field_hint_is_not_overwritten_by_domain_hint():
    task = {"task_id":"t7","entity":"Hue","domain":"GEOGRAPHY","question":"Hue ở đâu?"}
    evidence = {
        "status":"CONFLICT",
        "evidence":[
            {"source":"wikipedia","claim_field":"name","claim_value":"Huế"},
            {"source":"openstreetmap","claim_field":"name","claim_value":"Đà Nẵng"},
        ],
        "source_family_names":["wikimedia","osm"],
        "conflict_details":[{
            "claim_key":"Hue|name",
            "claim_field":"name",
            "source_families":["wikimedia","osm"],
        }],
    }
    out = AdaptiveResearchEngine().followups(task, evidence, max_questions=1)
    assert out[0]["preferred_source"] == "wikipedia"
    assert out[0]["preferred_source_family"] == "wikimedia"
