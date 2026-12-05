import json

import self_qa_engine as qa


def test_research_memory_uses_decision_memory_schema():
    row = {
        "memory_id": "rm:1",
        "question": "Q",
        "domain": "HISTORY",
        "decision": "RESEARCH_AGAIN",
        "source_stats": {"source_count": 1, "source_families": 1, "status": "CANDIDATE"},
        "observed_at": "2026-12-05T00:00:00Z",
    }
    assert qa.validate_research_memory(row)["passed"] is True


def test_missing_validated_knowledge_is_a_release_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    result = qa.audit_jsonl(tmp_path / "data" / "warehouse" / "validated_knowledge.jsonl",
                            qa.validate_knowledge, required=True, min_records=1)
    assert result["passed"] is False
    assert result["errors"][0]["error"] == "required_file_missing"


def test_empty_validated_knowledge_is_a_release_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "validated_knowledge.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    result = qa.audit_jsonl(path, qa.validate_knowledge, required=True, min_records=1)
    assert result["passed"] is False


def test_validated_knowledge_requires_independent_provenance():
    row = {
        "knowledge_id": "k:1", "domain": "HISTORY", "entity": "Huế", "question": "Q", "value": "A",
        "status": "VERIFIED", "confidence": 0.9, "evidence_grade": "MULTI_FAMILY",
        "sources": ["source-a", "source-b"], "source_families": ["a", "b"],
        "provenance": [{"source": "source-a"}, {"source": "source-b"}],
    }
    assert qa.validate_knowledge(row)["passed"] is True
    row["source_families"] = ["a"]
    assert qa.validate_knowledge(row)["passed"] is False


def test_verified_weather_can_use_its_domain_policy_single_family():
    row = {
        "knowledge_id": "k:weather", "domain": "WEATHER", "entity": "Đà Nẵng",
        "question": "Dự báo 7 ngày", "value": {"forecast_days": 7},
        "status": "VERIFIED", "confidence": 0.74, "evidence_grade": "SINGLE_FAMILY",
        "sources": ["open_meteo"], "source_families": ["open_meteo"],
        "provenance": [{"source": "open_meteo"}],
    }
    assert qa.validate_knowledge(row)["passed"] is True
    row["domain"] = "HISTORY"
    assert qa.validate_knowledge(row)["passed"] is False
