"""Isolated verification-to-reader holdout on an unchanged fixture set."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import knowledge_layer
from evidence_engine import EvidenceEngine
from internet_acquisition_pipeline import run
from knowledge_event_bus import KnowledgeEventBus, read_event_rows, read_knowledge_events
from knowledge_promotion_engine import KnowledgePromotionEngine
from knowledge_sync_engine import KnowledgeSyncEngine
from selfqa_feedback_loop import offline
from validation_brain import ValidationBrain


TASK = {"entity": "Nhà Trưng bày Lam Giả Lập", "entity_id": "qa:lam-exhibit",
        "question": "Nhà trưng bày mở cửa lần đầu vào năm nào?",
        "topic_id": "topic:09", "domain": "HISTORY"}
ORIGINAL = "Nhà trưng bày giả lập mở cửa năm 1904."
ALTERNATIVE = "Nhà trưng bày giả lập mở cửa năm 1907."


def observations(value):
    return [{**TASK, "claim_key": "qa:lam-exhibit-opening", "source": source,
             "value": value, "confidence": .93, "locator": "Synthetic p. 5",
             "url": f"https://example.invalid/{source}/lam-exhibit"}
            for source in ("wikipedia", "unesco")]


@pytest.fixture
def lane(tmp_path, monkeypatch):
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    promoter = KnowledgePromotionEngine(tmp_path)
    bus = KnowledgeEventBus(tmp_path)
    sync = KnowledgeSyncEngine(tmp_path)
    empty_seed = tmp_path / "seed.json"
    empty_seed.write_text('{"records": []}\n', encoding="utf-8")
    monkeypatch.setattr(knowledge_layer, "VERIFIED_KNOWLEDGE_FILE", str(promoter.path))
    monkeypatch.setattr(knowledge_layer, "TYPED_SEED_FILE", str(empty_seed))

    def execute(rows):
        collector = SimpleNamespace(collect=lambda task, limit: {"observations": rows, "sources": []})
        # Re-open the same independent file authority and checkpoint on each call.
        settings = SimpleNamespace(environ={"HDVIA_AUTOMATION_STOP": "0"})
        with offline(), patch("research_task_admission.os", settings):
            return run(TASK, collector, ValidationBrain(), EvidenceEngine(),
                       KnowledgePromotionEngine(tmp_path), KnowledgeEventBus(tmp_path),
                       KnowledgeSyncEngine(tmp_path))

    receipts = sync.state.with_name("downstream_propagation_receipts.jsonl")
    paths = [promoter.path, bus.path, receipts, sync.state]
    return execute, bus, receipts, paths


def assert_exact_revision(claim):
    current, = knowledge_layer.load_typed_claims()
    assert (current["knowledge_id"], current["revision"], current["value"]) == (
        claim["knowledge_id"], 1, ORIGINAL,
    )


def test_public_verified_handoff_replays_exactly(lane):
    execute, bus, receipts, paths = lane
    result = execute(observations(ORIGINAL))
    assert result["promotion"]["promoted"] and result["evidence"]["source_families"] == 2
    claim = result["promotion"]["record"]
    assert claim["revision"] == 1 and claim["publication_status"] == "APPROVED_FOR_PUBLICATION"
    assert_exact_revision(claim)
    verified, update = read_knowledge_events(bus.path)
    ready, notification = read_event_rows(receipts)
    assert (verified["type"], update["type"]) == ("KNOWLEDGE_VERIFIED", "KNOWLEDGE_UPDATED")
    assert ready["status"] == "READY_FOR_DOWNSTREAM_CONSUMPTION"
    assert notification["status"] == "UPDATE_NOTIFICATION_ONLY"
    assert ready["event_id"] == verified["event_id"]
    for key in ("knowledge_id", "revision", "entity_id", "topic_id"):
        assert ready[key] == claim[key]
    assert ready["consumer_confirmed"] is False
    before = [path.read_bytes() for path in paths]
    replay = execute(observations(ORIGINAL))
    assert replay["promotion"]["reason"] == "ALREADY_CURRENT"
    assert replay["sync"]["processed"] == 0
    assert [path.read_bytes() for path in paths] == before


@pytest.mark.parametrize("disposition", ["pending", "unpublished", "wrong-question"])
def test_ineligible_evidence_cannot_replace_or_propagate_verified_revision(lane, disposition):
    execute, _, _, paths = lane
    result = execute(observations(ORIGINAL))
    assert result["promotion"]["promoted"]
    claim = result["promotion"]["record"]
    before = [path.read_bytes() for path in paths]
    rows = observations(ALTERNATIVE)
    if disposition == "pending":
        rows[1]["status"] = "PENDING_REVIEW"
    elif disposition == "unpublished":
        rows[1]["publication_status"] = "NOT_PUBLISHED"
    else:
        for row in rows:
            row["question"] = "Nhà trưng bày mở lại lần thứ hai vào năm nào?"
    result = execute(rows)
    if disposition == "wrong-question":
        assert result["evidence"]["task_scope_rejections"] == {"WRONG_SCOPE": 2}
    assert result["evidence"]["status"] != "VERIFIED"
    assert result["promotion"]["promoted"] is False
    assert result["events"] == [] and result["sync"]["processed"] == 0
    assert [path.read_bytes() for path in paths] == before
    assert_exact_revision(claim)
