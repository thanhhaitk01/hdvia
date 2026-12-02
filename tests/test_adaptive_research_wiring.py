"""End-to-end regression for adaptive research task metadata propagation."""
from adaptive_research_engine import AdaptiveResearchEngine
from research_brain import ResearchBrain
from source_research_engine import SourceResearchEngine

def test_followup_exclusions_survive_research_planning_and_collection():
    task = {
        "task_id": "t1",
        "entity": "Hue",
        "entity_id": "hue",
        "domain": "GEOGRAPHY",
        "question": "Hue ở đâu?",
    }
    evidence = {
        "status": "CONFLICT",
        "evidence": [{"source": "wikipedia"}, {"source": "openstreetmap"}],
        "source_family_names": ["wikimedia", "osm"],
    }
    followup = AdaptiveResearchEngine().followups(task, evidence, max_questions=1)[0]
    planned = ResearchBrain().plan([followup], max_tasks=1)[0]

    assert planned["research_strategy"] == "INDEPENDENT_SOURCE_REQUIRED"
    assert set(planned["excluded_sources"]) == {"wikipedia", "openstreetmap"}
    assert set(planned["excluded_source_families"]) == {"wikimedia", "osm"}
    assert planned["parent_task_id"] == "t1"

    collector = SourceResearchEngine()
    calls = []
    collector.connector_manager.can_collect = lambda source: True
    collector._call = lambda source, entity, question, task: calls.append(source) or {"ok": True, "data": {"source": source}}
    result = collector.collect(planned, limit=3)

    assert not (set(calls) & {"wikipedia", "openstreetmap"})
    assert result["skipped_sources"]
    assert any(x["reason"] == "EXCLUDED_PREVIOUS_SOURCE_FAMILY" for x in result["skipped_sources"])

def test_atomic_conflict_stays_conflict_and_triggers_independent_strategy():
    from evidence_engine import EvidenceEngine

    rows = [
        {"claim_key": "hue|where", "source": "wikipedia", "claim_value": "Hue", "confidence": 0.65},
        {"claim_key": "hue|where", "source": "openstreetmap", "claim_value": "Da Nang", "confidence": 0.65},
    ]
    evidence = EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert evidence["status"] == "CONFLICT"
    followup = AdaptiveResearchEngine().followups(
        {"task_id": "t-conflict", "entity": "Hue", "entity_id": "hue",
         "domain": "GEOGRAPHY", "question": "Hue ở đâu?"},
        evidence,
        max_questions=1,
    )[0]
    assert followup["research_strategy"] == "INDEPENDENT_SOURCE_REQUIRED"
    assert set(followup["excluded_sources"]) == {"wikipedia", "openstreetmap"}

def test_adaptive_followup_uses_contextual_question_as_search_seed():
    task = {
        "task_id": "t-query",
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "question": "Hue ở đâu?",
        "research_strategy": "INDEPENDENT_SOURCE_REQUIRED",
    }
    collector = SourceResearchEngine()
    seen = []
    collector.connector_manager.can_collect = lambda source: True
    collector._call = lambda source, entity, question, task: seen.append(
        (entity, question)
    ) or {"ok": True, "data": {"title": "ok"}}
    collector.collect(task, limit=1)
    assert seen
    assert all(entity == "Hue" for entity, _ in seen)
    assert all(question == "Hue ở đâu?" for _, question in seen)

def test_adaptive_followup_source_seed_is_provider_appropriate():
    collector = SourceResearchEngine()
    task = {
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "question": "Hue ở đâu? — tọa độ và đơn vị hành chính nào xác nhận?",
        "research_strategy": "INDEPENDENT_SOURCE_REQUIRED",
    }

    assert collector._search_seed("open_meteo_geocoding", "Hue", task["question"], task) == "Hue"
    assert collector._search_seed("openstreetmap", "Hue", task["question"], task) == "Hue"
    assert collector._search_seed("wikidata", "Hue", task["question"], task) == "Hue"
    expected = "Hue Hue ở đâu? — tọa độ và đơn vị hành chính nào xác nhận?"
    assert collector._search_seed("wikipedia", "Hue", task["question"], task) == expected

def test_adaptive_followup_call_uses_provider_appropriate_seed(monkeypatch):
    import source_research_engine as sre

    collector = SourceResearchEngine()
    task = {
        "entity": "Hue",
        "question": "Hue ở đâu? — tọa độ và đơn vị hành chính nào xác nhận?",
        "research_strategy": "INDEPENDENT_SOURCE_REQUIRED",
    }
    seen = []

    def fake_wikipedia_search(query, **kwargs):
        seen.append(query)
        return {"ok": True, "data": {"title": "Hue"}}

    monkeypatch.setattr(sre, "wikipedia_search", fake_wikipedia_search)
    result = collector._call("wikipedia", "Hue", task["question"], task)

    assert result["ok"] is True
    assert seen == ["Hue Hue ở đâu? — tọa độ và đơn vị hành chính nào xác nhận?"]


def test_source_observation_extracts_stable_geography_claims():
    collector = SourceResearchEngine()
    observation = collector._observation(
        "open_meteo_geocoding",
        "Hue",
        "Hue ở đâu?",
        {"ok": True, "data": {"results": [
            {"name": "Huế", "latitude": 16.4637, "longitude": 107.5909, "admin1": "Thừa Thiên Huế"}
        ]}}
    )
    fields = {x["claim_field"] for x in observation["atomic_claims"]}
    values = {x["claim_field"]: x["claim_value"] for x in observation["atomic_claims"]}
    assert {"name", "coordinates", "admin_unit"} <= fields
    assert values["coordinates"] == "16.463700,107.590900"
    assert values["admin_unit"] == "Thừa Thiên Huế"

def test_adaptive_followup_preferred_provider_is_executed_first():
    collector = SourceResearchEngine()
    task = {
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "question": "Hue ở đâu? — tọa độ và đơn vị hành chính nào xác nhận?",
        "research_strategy": "INDEPENDENT_SOURCE_REQUIRED",
        "preferred_source": "openstreetmap",
        "preferred_source_family": "osm",
        "excluded_sources": ["wikipedia"],
        "excluded_source_families": ["wikimedia"],
    }
    collector.connector_manager.can_collect = lambda source: True
    calls = []
    collector._call = lambda source, entity, question, task: calls.append(source) or {
        "ok": True,
        "data": {"name": "Huế"},
    }
    collector.collect(task, limit=1)
    assert calls == ["openstreetmap"]

def test_adaptive_preferred_claim_fields_trigger_independent_fallback():
    collector = SourceResearchEngine()
    task = {
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "question": "Hue ở đâu? — tọa độ và đơn vị hành chính nào xác nhận?",
        "research_strategy": "INDEPENDENT_SOURCE_REQUIRED",
        "preferred_source": "openstreetmap",
        "preferred_source_family": "osm",
        "preferred_claim_fields": ["coordinates", "admin_unit"],
    }
    collector.connector_manager.can_collect = lambda source: True
    calls = []
    def fake_call(source, entity, question, task):
        calls.append(source)
        if source == "openstreetmap":
            return {"ok": True, "data": {"results": [{"name": "Huế"}]}}
        return {"ok": True, "data": {"results": [{
            "name": "Huế", "latitude": 16.4637, "longitude": 107.5909,
            "admin1": "Thừa Thiên Huế"
        }]}}
    collector._call = fake_call
    result = collector.collect(task, limit=1)
    assert calls[:2] == ["openstreetmap", "open_meteo_geocoding"]
    assert result["observation_count"] == 1
    fields = {
        x["claim_field"]
        for x in result["observations"][0]["atomic_claims"]
    }
    assert {"coordinates", "admin_unit"} <= fields
    assert any(x["reason"] == "NO_PREFERRED_CLAIM_FIELDS" for x in result["skipped_sources"])


def test_adaptive_provider_target_survives_research_planning():
    task = {
        "task_id": "t-provider",
        "entity": "Hue",
        "entity_id": "hue",
        "domain": "GEOGRAPHY",
        "question": "Hue ở đâu?",
        "preferred_source": "openstreetmap",
        "preferred_source_family": "osm",
    }
    planned = ResearchBrain().plan([task], max_tasks=1)[0]
    assert planned["preferred_source"] == "openstreetmap"
    assert planned["preferred_source_family"] == "osm"
    assert "preferred_claim_fields" not in planned


def test_adaptive_followup_gets_distinct_task_identity():
    rb = ResearchBrain()
    parent = {"question": "Hue ở đâu?", "entity": "Hue", "domain": "GEOGRAPHY"}
    followup = {
        "question": "Hue ở đâu? — có nguồn độc lập nào xác nhận không?",
        "entity": "Hue",
        "domain": "GEOGRAPHY",
        "parent_task_id": "r:parent123",
    }
    parent_task = rb.plan([parent])[0]
    followup_task = rb.plan([followup])[0]
    assert followup_task["task_id"] != parent_task["task_id"]
    assert followup_task["task_id"] != "r:parent123"
