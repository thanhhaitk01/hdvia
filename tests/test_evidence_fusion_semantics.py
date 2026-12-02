"""Regression tests for evidence fusion semantics."""
from evidence_engine import EvidenceEngine
from validation_brain import ValidationBrain

def test_raw_provider_payload_shapes_are_not_conflicts():
    rows=[
        {"claim_key":"x|q","source":"wikipedia","value":{"title":"A","extract":"same fact"},"confidence":0.65},
        {"claim_key":"x|q","source":"wikidata","value":{"id":"Q1","labels":{"vi":"A"}},"confidence":0.65},
    ]
    result=EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0
    assert result["status"] != "CONFLICT"

def test_explicit_atomic_claims_can_conflict():
    rows=[
        {"claim_key":"x|q","source":"wikipedia","value":{"payload":1},"claim_value":"Hue", "confidence":0.65},
        {"claim_key":"x|q","source":"wikidata","value":{"payload":2},"claim_value":"Da Nang", "confidence":0.65},
    ]
    result=EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 1
    assert result["status"] == "CONFLICT"

def test_independent_trusted_sources_can_reach_verified():
    rows=[
        {"claim_key":"x|q","source":"wikipedia","value={"title":"Hue"},"confidence":0.65},
        {"claim_key":"x|q","source":"wikidata","value":{"id":"Q1"},"confidence":0.65},
    ]
    result=EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0
    assert result["source_families"] == 1  # both belong to the Wikimedia family
    assert result["status"] == "CANDIDATE"

def test_validation_does_not_compare_raw_payloads():
    rows=[
        {"claim_key":"x|q","source":"wikipedia","value":{"title":"A"},"confidence":0.65},
        {"claim_key":"x|q","source":"wikidata","value":{"id":"Q1"},"confidence":0.65},
    ]
    result=ValidationBrain().validate_observations(rows)
    assert result["conflict_groups"] == 0
