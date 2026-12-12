"""Same-host synchronization; synthetic local review records only."""
import json
import multiprocessing as mp
from pathlib import Path
from unittest.mock import patch
import pytest
from knowledge_event_bus import KnowledgeEventBus, read_event_rows
from knowledge_sync_engine import KnowledgeSyncEngine


def _review(i):
    return {"task_id": f"fixture:{i}", "status": "EXACT_TITLE_REVIEW_REQUIRED",
            "reference_only": True, "claim_verified": False,
            "publication_authorized": False}


def _worker(root, offset):
    bus = KnowledgeEventBus(root)
    for i in range(12):
        bus.publish("CATALOG_REFERENCE_REVIEWED", _review(offset+i))
    bus.publish("CATALOG_REFERENCE_REVIEWED", _review("common"))
    KnowledgeSyncEngine(root).sync()


def test_concurrent_publish_and_sync(tmp_path):
    ctx = mp.get_context("spawn")
    workers = [ctx.Process(target=_worker, args=(str(tmp_path), 12*i)) for i in range(4)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(20)
        if worker.is_alive():
            worker.terminate()
            worker.join()
        assert worker.exitcode == 0
    sync = KnowledgeSyncEngine(tmp_path)
    assert sync.sync()["processed"] == 0
    events = read_event_rows(KnowledgeEventBus(tmp_path).path)
    assert len(events) == len({e["event_id"] for e in events}) == 49
    refs = sync.catalog_references_for([f"fixture:{i}" for i in range(48)] + ["fixture:common"])
    assert len(refs) == 49
    assert all(r["claim_verified"] is False and r["publication_authorized"] is False for r in refs)
    assert sync.sync()["total_processed"] == 49


def test_resume_after_index_write_before_checkpoint(tmp_path):
    bus = KnowledgeEventBus(tmp_path)
    bus.publish("CATALOG_REFERENCE_REVIEWED", _review(1))
    sync = KnowledgeSyncEngine(tmp_path)
    real = sync._atomic_write
    def fail_checkpoint(path, value):
        if path == sync.state:
            raise OSError("fixture interruption")
        real(path, value)
    with patch.object(sync, "_atomic_write", side_effect=fail_checkpoint):
        with pytest.raises(OSError):
            sync.sync()
    restarted = KnowledgeSyncEngine(tmp_path)
    assert restarted.sync()["processed"] == 1
    assert restarted.catalog_references_for(["fixture:1"]) == [_review(1)]
    assert restarted.sync()["processed"] == 0
    assert restarted.sync()["total_processed"] == 1


def test_corruption_preserved(tmp_path):
    bus = KnowledgeEventBus(tmp_path)
    bus.publish("CATALOG_REFERENCE_REVIEWED", _review(2))
    sync = KnowledgeSyncEngine(tmp_path)
    sync.catalog_references.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError):
        sync.sync()
    assert sync.catalog_references.read_text() == "{broken"
    assert not sync.state.exists()
    with bus.path.open("a", encoding="utf-8") as stream:
        stream.write("{broken")
    prior = bus.path.read_bytes()
    with pytest.raises(ValueError):
        bus.publish("CATALOG_REFERENCE_REVIEWED", _review(3))
    assert bus.path.read_bytes() == prior
    with pytest.raises(ValueError):
        sync.sync()
    assert not sync.state.exists()


def test_unknown_kind_advances_without_counting(tmp_path):
    bus = KnowledgeEventBus(tmp_path)
    bus.publish("UNRELATED_FIXTURE", {})
    sync = KnowledgeSyncEngine(tmp_path)
    report = sync.sync()
    assert report["processed"] == 0 and report["last_event_index"] == 1
    assert sync.sync()["processed"] == 0


def test_propagation_distinguishes_exact_public_claim_from_held_record_and_notice(tmp_path):
    bus = KnowledgeEventBus(tmp_path)
    url = "https://example.invalid/fixture"
    claim = {"knowledge_id":"qa:claim", "entity_id":"qa:entity", "entity":"Fixture",
             "domain":"HISTORY", "topic_id":"topic:09", "revision":1,
             "status":"VERIFIED","publication_status":"APPROVED_FOR_PUBLICATION",
             "value":"Synthetic QA fact","sources":[url],
             "provenance":[{"url":url,"source":"QA","locator":"p.1"}]}
    bus.publish("KNOWLEDGE_VERIFIED", claim)
    bus.publish("KNOWLEDGE_VERIFIED", dict(claim, revision=2, publication_status="AWAITING_SCOPE_REVIEW"))
    bus.publish("KNOWLEDGE_VERIFIED", {k:v for k,v in claim.items() if k!="revision"})
    bus.publish("KNOWLEDGE_UPDATED", {k:claim[k] for k in
        ("knowledge_id","entity_id","topic_id","revision","publication_status")})
    sync = KnowledgeSyncEngine(tmp_path)
    assert sync.sync()["processed"] == 4
    out = sync.state.with_name("downstream_propagation_receipts.jsonl")
    rows = read_event_rows(out)
    assert [r["status"] for r in rows] == [
        "READY_FOR_DOWNSTREAM_CONSUMPTION", "HOLD_SCOPE_OR_REVISION_REVIEW",
        "HOLD_SCOPE_OR_REVISION_REVIEW", "UPDATE_NOTIFICATION_ONLY"]
    assert rows[0]["entity_id"]=="qa:entity" and rows[0]["topic_id"]=="topic:09"
    assert rows[0]["revision"]==1 and len(rows[0]["targets"])==5
    assert all(not r["targets"] for r in rows[1:])
    assert all(r["consumer_confirmed"] is False for r in rows)
    assert sync.sync()["processed"] == 0
    assert read_event_rows(out) == rows
