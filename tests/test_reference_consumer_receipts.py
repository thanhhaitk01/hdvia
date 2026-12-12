"""Real local producer and conversation consumer boundary; no network."""
import pytest
from knowledge_event_bus import KnowledgeEventBus, read_event_rows
from knowledge_sync_engine import KnowledgeSyncEngine


def entry(revision=123, **overrides):
    return {"task_id": "r:fixture", "entity_id": "dst:fixture", "revision": revision,
            "status": "EXACT_TITLE_REVIEW_REQUIRED", "reference_only": True,
            "claim_verified": False, "publication_authorized": False, **overrides}


def test_selected_reference_receipt_is_exact_and_idempotent(tmp_path):
    bus = KnowledgeEventBus(tmp_path)
    sync = KnowledgeSyncEngine(tmp_path)
    bus.publish("CATALOG_REFERENCE_REVIEWED", entry())
    assert sync.sync()["processed"] == 1
    path = sync.state.with_name("reference_consumer_receipts.jsonl")
    assert not path.exists()  # ready is not consumed
    assert sync.select_conversation_reference(["r:other"], entity_id="dst:fixture") is None
    assert sync.select_conversation_reference(["r:fixture"], entity_id="dst:other") is None
    assert not path.exists()
    assert sync.select_conversation_reference(["r:fixture"], entity_id="dst:fixture") == entry()
    restarted = KnowledgeSyncEngine(tmp_path)
    assert restarted.select_conversation_reference(["r:fixture"], entity_id="dst:fixture") == entry()
    receipt, = read_event_rows(path)
    assert receipt["status"] == "REFERENCE_SELECTED" and receipt["consumer"] == "CONVERSATION"
    assert receipt["claim_verified"] is False and receipt["publication_authorized"] is False
    assert "question" not in receipt and "user_id" not in receipt
    bus.publish("CATALOG_REFERENCE_REVIEWED", entry(124))
    restarted.sync()
    assert restarted.select_conversation_reference(["r:fixture"], entity_id="dst:fixture") == entry(124)
    assert [r["revision"] for r in read_event_rows(path)] == [123, 124]


@pytest.mark.parametrize("override", [{"reference_only": False}, {"claim_verified": True},
                                       {"publication_authorized": True}, {"revision": True}])
def test_unacceptable_reference_is_not_acknowledged(tmp_path, override):
    sync = KnowledgeSyncEngine(tmp_path)
    KnowledgeEventBus(tmp_path).publish("CATALOG_REFERENCE_REVIEWED", entry(**override))
    sync.sync()
    assert sync.select_conversation_reference(["r:fixture"], entity_id="dst:fixture") is None
    assert not sync.state.with_name("reference_consumer_receipts.jsonl").exists()


def test_corrupt_receipt_fails_closed(tmp_path):
    sync = KnowledgeSyncEngine(tmp_path)
    KnowledgeEventBus(tmp_path).publish("CATALOG_REFERENCE_REVIEWED", entry())
    sync.sync()
    path = sync.state.with_name("reference_consumer_receipts.jsonl")
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError):
        sync.select_conversation_reference(["r:fixture"], entity_id="dst:fixture")
    assert path.read_text() == "{broken"


def test_orchestrator_consumes_exact_reference(tmp_path):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from research_brain import task_identity
    orch = IntelligenceOrchestrator(tmp_path, runtime_root=tmp_path)
    entity = {"entity_id": "dst:fixture", "name": "Fixture"}
    question = "Lịch sử địa điểm thử nghiệm"
    task_id = task_identity({"entity_id": entity["entity_id"], "domain": "HISTORY", "question": question})
    orch.events.publish("CATALOG_REFERENCE_REVIEWED", entry(task_id=task_id))
    orch.knowledge_sync.sync()
    recognition = {"entities": [entity], "ambiguities": []}
    assert orch.answer_reference("Câu hỏi khác", recognition) is None
    assert orch.answer_reference(question, {**recognition, "ambiguities": ["fixture"]}) is None
    path = orch.knowledge_sync.state.with_name("reference_consumer_receipts.jsonl")
    assert not path.exists()
    reference = orch.answer_reference(question, recognition)
    assert reference["verified"] is False and reference["publication_authorized"] is False
    assert reference["source_url"].endswith("oldid=123")
    assert orch.answer_reference(question, recognition) == reference
    receipt, = read_event_rows(path)
    assert receipt["task_id"] == task_id
    path.write_text("{broken", encoding="utf-8")
    assert orch.answer_reference(question, recognition) is None
    assert path.read_text() == "{broken"
