import hashlib
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evidence_engine import EvidenceEngine
from internet_acquisition_pipeline import run
from knowledge_claims import ledger_rows
from knowledge_promotion_engine import KnowledgePromotionEngine
from qa.evolution_safety import proposal_request, scoped_patch_review, static_review
from validation_brain import ValidationBrain


TASK = {"entity_id": "qa:station", "entity": "Trạm thử nghiệm", "domain": "HISTORY",
        "question": "Mốc của trạm?", "topic_id": "topic:09"}
OBSERVATION = {"claim_key": "qa:station:opening", "source": "wikipedia", "value": 1900,
               "url": "https://example.invalid/document", "locator": "p. 1", "confidence": .93}


@pytest.mark.usefixtures("model_research_stop")
@pytest.mark.parametrize("override", [
    {"status": "REVOKED"}, {"status": "PENDING_REVIEW"}, {"status": "EXPIRED"},
    {"publication_status": "NOT_PUBLISHED"}, {"review_only": True},
    {"claim_value": 1900, "value": 2000}, {"claim_value": " ", "value": {"number": 1900}},
    {"claim_value": 1900, "value": {"number": float("inf")}},
])
def test_held_or_inconsistent_observation_cannot_complete_normal_research(tmp_path, monkeypatch, override):
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file")
    provider = {**OBSERVATION, "source": "unesco", **override}
    collector = SimpleNamespace(collect=lambda task, limit: {"observations": [OBSERVATION, provider]})
    promoter = KnowledgePromotionEngine(tmp_path)
    event_bus = Mock()
    event_bus.publish.return_value = {"event_id": "qa:event"}
    outcome = run(TASK, collector, ValidationBrain(), EvidenceEngine(), promoter, event_bus)
    assert outcome["evidence"]["status"] == "CANDIDATE"
    assert outcome["evidence"]["source_families"] == 1
    assert outcome["evidence"]["selected"] == OBSERVATION
    assert outcome["promotion"]["reason"] == "NOT_VERIFIED"
    event_bus.publish.assert_not_called()
    assert not promoter.path.exists()


@pytest.mark.parametrize("observations", [
    [None], {"source": ["bad source"]}, [{"source": ["bad source"]}],
    [{"source": "synthetic", "attribution": float("nan")}],
    [{"source": "synthetic", "attribution": "\ud800"}],
    [{"source": "synthetic", "value": {1: "non-string key", "1": "collision"}}],
    [{"source": "synthetic", "status": "REJECTED"}],
])
def test_invalid_evidence_cannot_poison_existing_file_or_reach_postgres(tmp_path, monkeypatch, observations):
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file")
    promoter = KnowledgePromotionEngine(tmp_path)
    evidence = {"status": "VERIFIED", "selected": {"value": 1900}, "evidence": [OBSERVATION]}
    first = promoter.promote(TASK, evidence)
    assert first["promoted"]
    before = promoter.path.read_bytes()
    invalid_evidence = {**evidence, "evidence": observations}
    assert not promoter.promote(TASK, invalid_evidence)["promoted"]
    assert promoter.path.read_bytes() == before
    with promoter.path.open("rb") as stream:
        assert list(ledger_rows(stream)) == [first["record"]]
    assert promoter.promote(TASK, evidence)["reason"] == "ALREADY_CURRENT"

    remote = Mock(side_effect=AssertionError("Malformed evidence must be rejected before DB access"))
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setattr("knowledge_promotion_engine.configured_postgres", remote)
    assert not promoter.promote(TASK, invalid_evidence)["promoted"]
    remote.assert_not_called()


def test_observation_status_does_not_return_authority_for_diagnostics():
    held = {**OBSERVATION, "status": "REVOKED"}
    malformed = {**OBSERVATION, "source": ["wikipedia"]}
    outcome = ValidationBrain().validate_observations([held, malformed])
    assert outcome["status"] == "UNVERIFIED"
    assert outcome["selected"] is None
    assert EvidenceEngine().assess([held, malformed], "HISTORY")["source_families"] == 0


@pytest.mark.usefixtures("model_research_stop")
def test_exact_question_retains_provenance_and_other_question_stays_held(tmp_path, monkeypatch):
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file")
    observation = {**OBSERVATION, "question": TASK["question"]}
    matching = {**observation, "source": "unesco", "question": TASK["question"].upper()}
    wrong_question = {**matching, "question": "Mốc của công trình bên cạnh?", "confidence": .99}
    collector = SimpleNamespace(collect=lambda task, limit: {
        "observations": [observation, matching, wrong_question],
    })
    promoter = KnowledgePromotionEngine(tmp_path)
    outcome = run(TASK, collector, ValidationBrain(), EvidenceEngine(), promoter)
    assert outcome["evidence"]["task_scope_rejections"] == {"WRONG_SCOPE": 1}
    assert outcome["promotion"]["record"]["provenance"] == [observation, matching]
    assert outcome["promotion"]["record"]["revision"] == 1
    before = promoter.path.read_bytes()
    review = promoter.promote(TASK, {**outcome["evidence"], "selected": wrong_question})
    assert review["hold_detail"] == "OBSERVATION_TASK_SCOPE_MISMATCH"
    assert review["field"] == "question"
    assert promoter.path.read_bytes() == before


def test_changed_call_arguments_in_proposed_patch_require_new_capability_review():
    old = "def prepare(path):\n    path.write_text('bản nháp A')\n"
    new = "def prepare(path):\n    path.write_text('bản nháp B')\n"
    request = proposal_request("a" * 40, "evolution:" + "b" * 64, "ANSWER_EXECUTION_REPAIR")
    baseline_digest = hashlib.sha256(old.encode()).hexdigest()
    for report in (
        static_review(request, "conversation_engine.py", old, new),
        scoped_patch_review(request, "conversation_engine.py", old,
                            {"target": "prepare", "before_sha256": baseline_digest, "replacement": new},
                            expected_base_sha256=baseline_digest),
    ):
        assert report["state"] == "HOLD_NEW_CAPABILITY_REVIEW"
        assert report["new_sensitive_call_names"] == ["write_text"]
        assert report["execution_authorized"] is False
        assert report["source_write_authorized"] is False
        assert report["security_verified"] is False
