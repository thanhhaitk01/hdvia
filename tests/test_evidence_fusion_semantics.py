"""Regression tests for evidence fusion semantics."""
from evidence_engine import EvidenceEngine
from validation_brain import ValidationBrain
from source_research_engine import SourceResearchEngine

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
        {"claim_key":"x|q","source":"openstreetmap","value":{"payload":2},"claim_value":"Da Nang", "confidence":0.65},
    ]
    result=EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 1
    assert result["status"] == "CONFLICT"

def test_independent_trusted_sources_can_reach_verified():
    rows=[
        {"claim_key":"x|q","source":"wikipedia","value":{"title":"Hue"},"confidence":0.65},
        {"claim_key":"x|q","source":"openstreetmap","value":{"id":"way/1"},"confidence":0.65},
    ]
    result=EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0
    assert result["source_families"] == 2
    assert result["status"] == "VERIFIED"

def test_validation_does_not_compare_raw_payloads():
    rows=[
        {"claim_key":"x|q","source":"wikipedia","value":{"title":"A"},"confidence":0.65},
        {"claim_key":"x|q","source":"wikidata","value":{"id":"Q1"},"confidence":0.65},
    ]
    result=ValidationBrain().validate_observations(rows)
    assert result["conflict_groups"] == 0


def test_provider_atomic_claims_fuse_without_comparing_raw_payloads():
    rows = [
        {
            "claim_key": "Hue|Hue ở đâu?",
            "source": "wikipedia",
            "value": {"query": {"search": [{"title": "Huế"}]}},
            "confidence": 0.65,
            "atomic_claims": [
                {"claim_key": "Hue|name", "claim_field": "name",
                 "claim_value": "Huế", "source": "wikipedia", "confidence": 0.65}
            ],
        },
        {
            "claim_key": "Hue|followup",
            "source": "open_meteo_geocoding",
            "value": {"results": [{"name": "Huế", "latitude": 16.4637, "longitude": 107.5909}]},
            "confidence": 0.55,
            "atomic_claims": [
                {"claim_key": "Hue|name", "claim_field": "name",
                 "claim_value": "Huế", "source": "open_meteo_geocoding", "confidence": 0.55}
            ],
        },
    ]
    result = EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0
    assert result["source_families"] == 2
    assert result["atomic_claim_observations"] == 2
    assert result["status"] == "VERIFIED"


def test_atomic_claims_choose_entity_matching_result_over_first_search_hit():
    data = {
        "results": [
            {"name": "Da Nang", "latitude": 16.05, "longitude": 108.20},
            {"name": "Hue", "latitude": 16.4637, "longitude": 107.5909},
        ]
    }
    claims = SourceResearchEngine._atomic_claims("open_meteo_geocoding", "Hue", data)
    fields = {claim["claim_field"]: claim["claim_value"] for claim in claims}
    assert fields["name"] == "Hue"
    assert fields["coordinates"] == "16.463700,107.590900"


def test_name_diacritics_do_not_create_false_conflict():
    rows = [
        {"claim_key": "Hue|name", "claim_field": "name", "source": "wikipedia",
         "claim_value": "Huế", "confidence": 0.65},
        {"claim_key": "Hue|name", "claim_field": "name", "source": "wikidata",
         "claim_value": "Hue", "confidence": 0.65},
    ]
    result = EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0


def test_coordinate_precision_does_not_create_false_conflict():
    rows = [
        {"claim_key": "Hue|coordinates", "claim_field": "coordinates",
         "source": "openstreetmap", "claim_value": "16.463700,107.590900", "confidence": 0.65},
        {"claim_key": "Hue|coordinates", "claim_field": "coordinates",
         "source": "open_meteo_geocoding", "claim_value": "16.463699,107.590901", "confidence": 0.55},
    ]
    result = EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0


def test_same_source_family_aliases_do_not_create_factual_conflict():
    rows = [
        {"claim_key": "Hue|name", "claim_field": "name", "source": "wikipedia",
         "claim_value": "Huế", "confidence": 0.65},
        {"claim_key": "Hue|name", "claim_field": "name", "source": "wikidata",
         "claim_value": "Thành phố Huế", "confidence": 0.65},
    ]
    result = EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0


def test_independent_source_families_still_detect_real_conflict():
    rows = [
        {"claim_key": "Hue|name", "claim_field": "name", "source": "wikipedia",
         "claim_value": "Huế", "confidence": 0.65},
        {"claim_key": "Hue|name", "claim_field": "name", "source": "openstreetmap",
         "claim_value": "Đà Nẵng", "confidence": 0.65},
    ]
    result = EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 1


def test_entity_matching_ignores_vietnamese_diacritics():
    engine = SourceResearchEngine()
    data = {
        "results": [
            {"name": "Da Nang", "latitude": 16.05, "longitude": 108.20},
            {"name": "Hue", "latitude": 16.4637, "longitude": 107.5909},
        ]
    }
    claims = engine._atomic_claims("open_meteo_geocoding", "Huế", data)
    fields = {c["claim_field"]: c["claim_value"] for c in claims}
    assert fields["name"] == "Hue"
    assert fields["coordinates"] == "16.463700,107.590900"


def test_provider_descriptions_are_not_atomic_conflict_claims():
    engine = SourceResearchEngine()
    claims = engine._atomic_claims(
        "wikidata",
        "Hue",
        {"entities": {"Q1": {"label": "Hue", "id": "Q1", "description": "A historic city"}}},
    )
    assert {c["claim_field"] for c in claims} == {"name", "entity_id"}


def test_atomic_fields_do_not_conflict_with_each_other():
    engine = EvidenceEngine()
    observations = [
        {
            "source": "wikipedia",
            "claim_key": "Hue|where",
            "atomic_claims": [
                {"claim_key": "Hue|where", "claim_field": "name", "claim_value": "Huế", "confidence": 0.9},
                {"claim_key": "Hue|where", "claim_field": "coordinates", "claim_value": "16.4637,107.5909", "confidence": 0.9},
            ],
        },
        {
            "source": "openstreetmap",
            "claim_key": "Hue|where",
            "atomic_claims": [
                {"claim_key": "Hue|where", "claim_field": "name", "claim_value": "Hue", "confidence": 0.9},
                {"claim_key": "Hue|where", "claim_field": "coordinates", "claim_value": "16.4637,107.5909", "confidence": 0.9},
            ],
        },
    ]
    result = engine.assess(observations, domain="GEOGRAPHY")
    assert result["conflicts"] == 0
    assert result["status"] == "VERIFIED"


def test_administrative_name_prefixes_do_not_create_false_conflict():
    rows = [
        {"claim_key": "Da Nang|name", "claim_field": "name", "source": "wikipedia",
         "claim_value": "Đà Nẵng", "confidence": 0.65},
        {"claim_key": "Da Nang|name", "claim_field": "name", "source": "openstreetmap",
         "claim_value": "Thành phố Đà Nẵng", "confidence": 0.65},
    ]
    result = EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0


def test_administrative_name_prefixes_are_removed_only_from_known_name_fields():
    assert EvidenceEngine._claim_norm("Thành phố Đà Nẵng", "name") == "a nang"
    assert EvidenceEngine._claim_norm("Thành phố Đà Nẵng", "description") != "a nang"


def test_unmatched_geocoding_result_is_not_promoted_to_atomic_evidence():
    data = {
        "results": [
            {"name": "Krong Ana", "latitude": 12.464833, "longitude": 108.024794,
             "admin1": "Dak Lak"}
        ]
    }
    claims = SourceResearchEngine._atomic_claims("open_meteo_geocoding", "Sơn Trà", data)
    assert claims == []


def test_coordinate_centroid_differences_do_not_create_false_conflict():
    rows = [
        {"claim_key": "Da Nang|coordinates", "claim_field": "coordinates", "source": "open_meteo_geocoding",
         "claim_value": "16.067780,108.220830", "confidence": 0.65},
        {"claim_key": "Da Nang|coordinates", "claim_field": "coordinates", "source": "openstreetmap",
         "claim_value": "16.068501,108.224024", "confidence": 0.65},
    ]
    result = EvidenceEngine().assess(rows, "GEOGRAPHY")
    assert result["conflicts"] == 0
