import json

from autonomous_learning_loop import discover_entities
from entity_capability_engine import EntityCapabilityEngine
from internet_acquisition_pipeline import run as run_pipeline
from question_brain import QuestionBrain
from source_independence_engine import SourceIndependenceEngine
from source_registry import source_keys_for
from verification_policy_engine import VerificationPolicyEngine


def test_poi_candidates_enter_research_queue_without_name_dedup(tmp_path, monkeypatch):
    import autonomous_learning_loop as loop
    monkeypatch.setattr(loop, "BASE", tmp_path)
    path = tmp_path / "data" / "warehouse" / "poi_name_candidates_v1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "candidates": [
            {"candidate_id": "poi:a", "canonical_name_candidate": "Đền An",
             "candidate_status": "PENDING_ENTITY_RESOLUTION",
             "identity_resolution_status": "UNRESOLVED",
             "primary_place_type_id": "place_type:rel:03"},
            {"candidate_id": "poi:b", "canonical_name_candidate": "Đền An",
             "candidate_status": "PENDING_ENTITY_RESOLUTION",
             "identity_resolution_status": "UNRESOLVED",
             "primary_place_type_id": None},
            {"candidate_id": "poi:hold", "canonical_name_candidate": "Địa điểm đang giữ",
             "candidate_status": "HOLD_NAME_IDENTITY_MISMATCH",
             "identity_resolution_status": "HOLD_NAME_IDENTITY_MISMATCH"}
        ]
    }), encoding="utf-8")
    rows = discover_entities()
    by_id = {row["entity_id"]: row for row in rows}
    assert "poi:a" in by_id and "poi:b" in by_id
    assert by_id["poi:a"]["entity_type"] == "RELIGIOUS_SITE"
    assert by_id["poi:a"]["research_domains"] == [
        "GEOGRAPHY", "HISTORY", "CULTURE", "FESTIVAL", "FOOD", "RELIGION_BELIEF"
    ]
    assert "poi:hold" not in by_id


def test_question_brain_generates_religion_belief_questions_for_candidate():
    entity = {
        "entity_id": "poi:temple-1",
        "candidate_id": "poi:temple-1",
        "name": "Chùa Minh An",
        "entity_type": "RELIGIOUS_SITE",
    }
    rows = QuestionBrain().generate(entity, domains=["RELIGION_BELIEF"])
    assert rows
    assert all(row["domain"] == "RELIGION_BELIEF" for row in rows)
    assert all(row["candidate_id"] == "poi:temple-1" for row in rows)


def test_religion_belief_requires_two_independent_families():
    policy = VerificationPolicyEngine()
    assert policy.decide("RELIGION_BELIEF", .95, 1, 0)["decision"] == "CANDIDATE"
    assert policy.decide("RELIGION_BELIEF", .90, 2, 0)["decision"] == "VERIFIED"


def test_wikipedia_and_wikivoyage_are_not_independent_families():
    engine = SourceIndependenceEngine()
    result = engine.assess([
        {"source": "wikipedia"},
        {"source": "wikivoyage"},
        {"source": "wikidata"},
    ])
    assert result["independent_source_families"] == 1


def test_religion_domain_has_existing_readonly_connectors():
    sources = set(source_keys_for("RELIGION_BELIEF"))
    assert {"wikipedia", "wikidata", "wikivoyage", "openstreetmap"} <= sources


def test_candidate_claim_is_held_until_identity_and_curator_approval():
    class Collector:
        def collect(self, task, limit=5):
            return {"sources": [], "observations": []}

    class Validation:
        def validate_observations(self, observations):
            return {"ok": True}

    class Evidence:
        def assess(self, observations, domain):
            return {
                "status": "VERIFIED", "confidence": .95, "selected": {"value": "claim"},
                "evidence": [{"source": "wikipedia", "value": "claim"}]
            }

    class Promoter:
        called = False
        def promote(self, task, evidence):
            self.called = True
            return {"promoted": True}

    promoter = Promoter()
    result = run_pipeline(
        {"task_id": "t1", "entity": "Chùa Minh An", "entity_id": "poi:1",
         "candidate_id": "poi:1", "identity_resolution_status": "UNRESOLVED",
         "domain": "RELIGION_BELIEF", "question": "Lịch sử là gì?"},
        Collector(), Validation(), Evidence(), promoter
    )
    assert result["evidence"]["status"] == "VERIFIED"
    assert result["promotion"]["reason"] == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
    assert promoter.called is False
