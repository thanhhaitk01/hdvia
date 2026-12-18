"""Check evidence validity -> decision -> learning, without provider calls."""
import copy
import pytest
from intelligence_core import IntelligenceCore


def record():
    return {"guide_context": {}, "weather_signals": {},
            "evidence": {"confidence": "HIGH", "sources": ["fixture"], "status": "VERIFIED"},
            "data_status": "VERIFIED", "source_conflicts": {"conflicts": []},
            "knowledge_gaps": [], "guide_brief": "Nội dung minh họa đã có nguồn."}


@pytest.mark.parametrize("status", ["UNKNOWN", "PARTIAL", "REFERENCE", "CANDIDATE", "STALE", "REVOKED", "UNAVAILABLE"])
@pytest.mark.parametrize("location", ["record", "evidence"])
def test_status_cannot_be_rescued_by_high_confidence(status, location):
    r = record()
    if location == "record": r["data_status"] = status
    else: r["evidence"]["status"] = status
    before = copy.deepcopy(r)
    result = IntelligenceCore().run("Lịch sử Huế", r)
    assert result["decision"]["action"] == "RESEARCH"
    assert result["decision"]["evidence_boundaries"]
    assert result["self_evaluation"]["safe_to_answer"] is False
    assert result["self_evaluation"]["verified_truth"] is False
    assert result["knowledge_gap_queue"] and r == before


def test_explicit_conflict_without_rows_still_verifies():
    r = record(); r["evidence"]["status"] = "CONFLICT"
    result = IntelligenceCore().run("Lịch sử Huế", r)
    assert result["decision"]["action"] == "VERIFY"
    assert result["decision"]["conflicts"] == 0
    assert result["knowledge_gap_queue"]


@pytest.mark.parametrize("status", ["EXPIRED_OR_HISTORICAL", "PLANNED", "INVALID_VALIDITY"])
def test_time_sensitive_request_requires_validity_review(status):
    r = record(); r["source_freshness"] = {"items": [{"temporal_status": status}]}
    result = IntelligenceCore().run("Giờ mở cửa hôm nay", r)
    assert result["decision"]["action"] == "RESEARCH"
    assert result["knowledge_gap_queue"][0]["freshness_need"] == 1
    assert not result["self_evaluation"]["safe_to_answer"]


def test_historical_source_not_automatically_stale_for_history():
    r = record(); r["source_freshness"] = {"items": [{"temporal_status": "EXPIRED_OR_HISTORICAL"}]}
    result = IntelligenceCore().run("Lịch sử Huế", r)
    assert result["decision"]["action"] == "ANSWER"
    assert not result["decision"]["evidence_boundaries"]
    assert not result["knowledge_gap_queue"]
    assert result["self_evaluation"]["verified_truth"] is False


def test_stale_flag_not_overridden_by_structural_score():
    r = record(); r["stale"] = True
    result = IntelligenceCore().run("Lịch sử Huế", r)
    assert result["decision"]["action"] == "RESEARCH"
    assert result["self_evaluation"]["quality_score"] >= .8
    assert not result["self_evaluation"]["safe_to_answer"]


def test_safety_precedes_invalid_evidence():
    r = record(); r["data_status"] = "CONFLICT"; r["weather_signals"] = {"severe_weather_codes": [95]}
    result = IntelligenceCore().run("Thời tiết hôm nay", r)
    assert result["decision"]["action"] == "SAFETY_FIRST"
    assert result["knowledge_gap_queue"]
    assert not result["self_evaluation"]["safe_to_answer"]
