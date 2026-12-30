from hashlib import sha256
import json

import pytest

import media_warehouse
from conversation_engine import ConversationIntelligenceEngine
from qa.reviewed_qa_preflight import _media_inventory_coverage
from qa.selfqa_technical import _observation_error, observe_execution
from selfqa_catalog import catalog, fingerprint


QUESTION = "Rà kho ảnh Đà Nẵng xem có hồ sơ cần kiểm tra nguồn không?"


@pytest.mark.parametrize(("label", "entity_id", "state", "total"), [
    ("Đà Nẵng", "dst:da-nang", "REJECTED", 1),
    ("Đà Nẵng", "dst:hue", "REVOKED", 1),
    ("Đà Nẵng", "dst:da-nang", "QUARANTINED", 1),
    ("Huế", "dst:da-nang", "REJECTED", 0),
])
def test_inventory_observation_keeps_snapshot_separate_from_image_evidence(
        tmp_path, monkeypatch, label, entity_id, state, total):
    path = tmp_path / "index.json"
    raw = json.dumps({"records": [{"media_id": "qa-only", "entity_name": label,
                                 "entity_id": entity_id, "status": state,
                                 "publication_authorized": False}]}).encode()
    path.write_bytes(raw)
    monkeypatch.setattr(media_warehouse, "MEDIA_INDEX", path)
    result = ConversationIntelligenceEngine().answer(QUESTION, allow_inline_research=False)
    observed = observe_execution(QUESTION, result)
    assert _observation_error(observed) is None
    assert result["data_status"] == ("REFERENCE" if total else "UNKNOWN")
    assert observed["knowledge_evidence"] == [] and not result.get("media_evidence")
    audit = observed["media_inventory_audit"]
    assert audit["inventory_sha256"] == sha256(raw).hexdigest()
    assert audit["subject"] == "Đà Nẵng" and audit["entity_id"] == "dst:da-nang"
    assert audit["total"] == audit["blocked"] == total and audit["publishable"] == 0
    assert "records" not in audit and audit["publication_authorized"] is False
    for invalid in ({"entity_id": "dst:hue"}, {"inventory_sha256": "not a hash"},
                    {"total": -1}, {"blocked": True}, {"publishable": 2},
                    {"scope": "PIXEL_MATCH"}, {"publication_authorized": True}, {"external_calls": 1}):
        assert _observation_error({**observed, "media_inventory_audit": {**audit, **invalid}}) is not None
    assert _observation_error({**observed, "data_status": "VERIFIED"}) == "UNSUPPORTED_VERIFICATION"
    assert _observation_error({**observed, "question": "Đà Nẵng có ảnh mới nhất nào?"}) is not None


def test_bad_inventory_does_not_claim_a_successful_empty_read(tmp_path, monkeypatch):
    path = tmp_path / "index.json"
    monkeypatch.setattr(media_warehouse, "MEDIA_INDEX", path)
    path.write_text('{"records":[{"media_id":"duplicate"},{"media_id":"duplicate"}]}')
    result = ConversationIntelligenceEngine().answer(QUESTION, allow_inline_research=False)
    observed = observe_execution(QUESTION, result)
    assert result["data_status"] == "UNKNOWN" and "media_inventory_audit" not in observed
    assert observed["media_inventory_read"] == "INVALID" and _observation_error(observed) is None


@pytest.mark.parametrize("condition, status", [("missing", "MISSING"), ("unreadable", "UNREADABLE")])
def test_unavailable_inventory_reports_specific_read_failure(tmp_path, monkeypatch, condition, status):
    path = tmp_path / "index.json"
    monkeypatch.setattr(media_warehouse, "MEDIA_INDEX", path)
    if condition == "unreadable":
        path.mkdir()
    result = ConversationIntelligenceEngine().answer(QUESTION, allow_inline_research=False)
    observed = observe_execution(QUESTION, result)
    assert result["data_status"] == "UNKNOWN"
    assert "media_inventory_audit" not in observed
    assert not result.get("media_evidence") and not result["knowledge_evidence"]
    assert observed["media_inventory_read"] == status and _observation_error(observed) is None
    assert _observation_error({**observed, "media_inventory_read": "READ"}) == "INVALID_MEDIA_INVENTORY_READ"


@pytest.mark.parametrize("transition, coverage_state, successful, reason", [
    ("stable", "COMPLETE", 4, None), ("changed", "CHANGED", 4, None),
    ("corrupt", "INCOMPLETE", 3, "invalid"), ("missing", "INCOMPLETE", 3, "missing"),
    ("unreported", "INCOMPLETE", 3, "unreported"),
])
def test_inventory_coverage_reports_each_catalog_read(tmp_path, monkeypatch, transition, coverage_state,
                                                    successful, reason):
    path = tmp_path / "index.json"
    monkeypatch.setattr(media_warehouse, "MEDIA_INDEX", path)
    engine = ConversationIntelligenceEngine()
    questions = [catalog()[number - 1] for number in (38, 76, 114, 152)]
    observations = []
    for index, question in enumerate(questions):
        path.write_text('{"records": []}')
        if index == 1 and transition == "changed":
            path.write_text('{"records": [{"media_id": "hold", "status": "REJECTED"}]}')
        if index == 1 and transition == "corrupt":
            path.write_text('{invalid')
        if index == 1 and transition in {"missing", "unreported"}:
            path.unlink()
        observed = observe_execution(question, engine.answer(question, allow_inline_research=False))
        if index == 1 and transition == "unreported":
            observed.pop("media_inventory_read")
        assert _observation_error(observed) is None
        observations.append(observed)
    audits, coverage = _media_inventory_coverage(observations)
    assert coverage["state"] == coverage_state and coverage["requested"] == 4
    assert len(audits) == coverage["successful"] == successful
    assert [row["question_sha256"] for row in coverage["reads"]] == [fingerprint(q) for q in questions]
    for key in ("missing", "invalid", "unreadable", "unreported"):
        assert coverage[key] == (key == reason)


def test_public_verification_still_requires_real_citation():
    observation = {"question": "Đà Nẵng có ảnh đại diện nào?", "intent": "MEDIA", "ok": True,
                   "answer": "Ảnh lưu trong kho.", "data_status": "VERIFIED",
                   "subjects": [{"name": "Đà Nẵng", "entity_id": "dst:da-nang"}],
                   "evidence_count": 1, "sources": ["media index"],
                   "knowledge_evidence": [{"subject": "Đà Nẵng", "entity_id": "dst:da-nang",
                                           "status": "VERIFIED", "source_urls": []}]}
    assert _observation_error(observation) == "UNSUPPORTED_VERIFICATION"
    observation["knowledge_evidence"][0]["source_urls"] = ["https://example.invalid/photo-source"]
    assert _observation_error(observation) is None
