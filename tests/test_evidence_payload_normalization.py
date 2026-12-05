from evidence_engine import EvidenceEngine


def test_raw_provider_payloads_are_not_misclassified_as_conflicts():
    engine = EvidenceEngine()
    result = engine.assess([
        {
            "claim_key": "Hue|history",
            "source": "wikipedia",
            "value": {"query": {"search": [{"title": "Hue"}]}},
            "confidence": 0.65,
        },
        {
            "claim_key": "Hue|history",
            "source": "openstreetmap",
            "value": {"elements": [{"type": "node", "tags": {"name": "Hue"}}]},
            "confidence": 0.65,
        },
    ], domain="HISTORY")

    assert result["conflicts"] == 0
    assert result["uncomparable_observation_count"] == 2
    assert result["evidence_grade"] == "UNNORMALIZED_PROVIDER_PAYLOAD"
    assert result["status"] != "VERIFIED"


def test_explicit_normalized_claim_values_can_still_conflict():
    engine = EvidenceEngine()
    result = engine.assess([
        {
            "claim_key": "Hue|population",
            "source": "source_a",
            "value": {"raw": "payload-a"},
            "claim_value": "100",
            "confidence": 0.9,
        },
        {
            "claim_key": "Hue|population",
            "source": "source_b",
            "value": {"raw": "payload-b"},
            "claim_value": "200",
            "confidence": 0.9,
        },
    ], domain="GENERAL")

    assert result["conflicts"] == 1
    assert result["status"] == "CONFLICT"
