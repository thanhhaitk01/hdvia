from intelligence_orchestrator import IntelligenceOrchestrator
import intelligence_orchestrator as io


def test_adaptive_research_runs_second_round_and_preserves_exclusions(tmp_path, monkeypatch):
    calls = []

    def fake_pipeline(task, *args, **kwargs):
        calls.append(dict(task))
        if len(calls) == 1:
            evidence = {
                "status": "CANDIDATE",
                "selected": {"value": "Hue", "source": "wikipedia"},
                "confidence": 0.65,
                "independent_sources": 1,
                "source_families": 1,
                "evidence": [{"source": "wikipedia"}],
                "source_family_names": ["wikimedia"],
            }
        else:
            evidence = {
                "status": "VERIFIED",
                "selected": {"value": "Hue", "source": "openstreetmap"},
                "confidence": 0.80,
                "independent_sources": 1,
                "source_families": 1,
                "evidence": [{"source": "openstreetmap"}],
                "source_family_names": ["osm"],
            }
        return {
            "evidence": evidence,
            "promotion": {"promoted": False},
            "events": [],
            "fetch": {
                "sources": [{"source": "wikipedia"}] if len(calls) == 1 else [{"source": "openstreetmap"}],
                "observations": [{
                    "claim_key": "Huế|Huế ở đâu?|followup-check",
                    "entity": "Huế",
                    "question": task.get("question"),
                    "source": "wikipedia" if len(calls) == 1 else "openstreetmap",
                    "value": "Hue",
                    "confidence": 0.80,
                    "atomic_claims": [{
                        "claim_key": "Huế|name|followup-check",
                        "claim_field": "name",
                        "claim_value": "Huế",
                        "source": "wikipedia" if len(calls) == 1 else "openstreetmap",
                        "confidence": 0.80,
                    }],
                }],
            },
            "validation": {"observations": []},
        }

    monkeypatch.setattr(io, "run_internet_pipeline", fake_pipeline)
    orch = IntelligenceOrchestrator(str(tmp_path))
    cycle = {
        "research": {
            "tasks": [{
                "task_id": "seed-1",
                "entity": "Huế",
                "entity_id": "hue",
                "domain": "GEOGRAPHY",
                "question": "Huế ở đâu?",
            }]
        }
    }

    result = orch.execute_research_cycle(
        cycle,
        max_tasks=2,
        source_limit=2,
        research_rounds=2,
    )

    assert result["research_rounds_executed"] == 2
    assert result["executed_tasks"] == 2
    assert result["followup_execution_cap"] == 2
    assert calls[0]["research_strategy"] if "research_strategy" in calls[0] else True
    second = calls[1]
    assert second["research_strategy"] == "INDEPENDENT_SOURCE_REQUIRED"
    assert "wikipedia" in second["excluded_sources"]
    assert "wikimedia" in second["excluded_source_families"]
    assert result["verified_claims"] == 1
    assert result["promoted_claims"] == 1
    assert result["collected"][1]["internet_pipeline"]["evidence"]["status"] == "VERIFIED"
    fused = result["collected"][1]["internet_pipeline"]["evidence"]
    assert fused["observation_count"] == 2
    assert fused["source_families"] == 2
    assert fused["atomic_claim_observations"] == 2


def test_adaptive_fusion_does_not_conflict_unrelated_atomic_fields(tmp_path, monkeypatch):
    calls = []

    def fake_pipeline(task, *args, **kwargs):
        calls.append(dict(task))
        followup = len(calls) > 1
        source = "openstreetmap" if followup else "wikipedia"
        atomic = ([
            {"claim_key": "Hue|name", "claim_field": "name", "claim_value": "Hue",
             "source": source, "confidence": 0.80}
        ] if not followup else [
            {"claim_key": "Hue|coordinates", "claim_field": "coordinates",
             "claim_value": "16.4637,107.5909", "source": source, "confidence": 0.80},
            {"claim_key": "Hue|admin_unit", "claim_field": "admin_unit",
             "claim_value": "Hue", "source": source, "confidence": 0.80},
        ])
        return {
            "evidence": {"status": "CANDIDATE", "selected": {"value": "Hue", "source": source},
                         "confidence": 0.65, "independent_sources": 1, "source_families": 1,
                         "evidence": [{"source": source}], "source_family_names": ["osm" if followup else "wikimedia"]},
            "promotion": {"promoted": False}, "events": [],
            "fetch": {"sources": [{"source": source}], "observations": [{
                "claim_key": "Hue|question", "entity": "Hue", "question": task.get("question"),
                "source": source, "value": "Hue", "confidence": 0.80,
                "atomic_claims": atomic,
            }]},
            "validation": {"observations": []},
        }

    monkeypatch.setattr(io, "run_internet_pipeline", fake_pipeline)
    orch = IntelligenceOrchestrator(str(tmp_path))
    result = orch.execute_research_cycle({"research": {"tasks": [{
        "task_id": "seed-fields", "entity": "Hue", "entity_id": "hue", "domain": "GEOGRAPHY",
        "question": "Hue ở đâu?"
    }]}}, max_tasks=2, source_limit=2, research_rounds=2)

    fused = result["collected"][1]["internet_pipeline"]["evidence"]
    assert fused["conflicts"] == 0
    assert fused["status"] == "CANDIDATE"
    assert fused["atomic_claim_observations"] == 3
