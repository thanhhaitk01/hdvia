import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest

import media_warehouse as warehouse
from conversation_engine import ConversationIntelligenceEngine
from image_entity_resolution import VerifiedImageResolver


SUBJECT = {"name": "Đồi Mẫu", "entity_id": "dst:doi-mau", "is_geographic": True}
IMAGE = "https://example.invalid/image.jpg"
SOURCE = "https://commons.wikimedia.org/wiki/File:QA_fixture.jpg"
PROVIDER_ID = "Q987654321"


def resolve_fixture(*, observed="Đồi Mẫu", contradictions=None):
    adapter = Mock(live_image_vision=True)
    adapter.image.return_value = {
        "data": {"query": {"pages": {"1": {
            "title": "File:QA fixture Đồi Mẫu.jpg",
            "imageinfo": [{"url": IMAGE, "extmetadata": {
                "ImageDescription": {"value": "Đồi Mẫu"},
                "LicenseShortName": {"value": "CC BY 4.0"},
                "Artist": {"value": "QA fixture author"},
            }}],
        }}}},
    }
    adapter.wikidata_entity.return_value = {"ok": False}
    adapter.openverse_image.return_value = {"data": {"results": []}}
    adapter.verify_image.return_value = {"ok": True, "result": {"analysis": {
        "match_score": 98, "verdict": "MATCH", "observed_subjects": [observed],
        "contradictions": [] if contradictions is None else contradictions,
    }}}
    entity = {"wikidata": {"id": PROVIDER_ID, "label": SUBJECT["name"]}}
    return VerifiedImageResolver(adapter).resolve(SUBJECT["name"], entity=entity)


def stored_record(result, **changes):
    candidate = {"url": result["image_url"], "source_url": result["source_url"],
                 "license": result["provenance"]["license"], "artist": result["artist"]}
    candidate.update(changes)
    return warehouse.build_media_record(
        entity_id=SUBJECT["entity_id"], entity_name=SUBJECT["name"], provider_entity_id=PROVIDER_ID,
        identity_binding={"entity_id": SUBJECT["entity_id"], "entity_name": SUBJECT["name"],
                          "provider_entity_id": PROVIDER_ID,
                          "binding_method": warehouse.EXACT_IMAGE_SUBJECT_BINDING},
        candidate=candidate, score=result["score"], confidence=result["confidence"],
        evidence={"visual_verification": result["visual_verification"]},
    )


def test_explicit_pixel_match_must_be_for_the_requested_subject():
    result = resolve_fixture(observed="Tháp Mẫu")
    assert not result["ok"]
    assert result["reason"] == "pixel_evidence_rejected"
    assert result["visual_verification"]["verdict"] == "UNCERTAIN"
    assert not resolve_fixture(observed="Đồi Mầu")["ok"]
    assert not resolve_fixture(contradictions=False)["ok"]


def test_resolver_proof_stays_bound_to_subject_urls_and_provider_identity():
    result = resolve_fixture()
    assert result["ok"]
    assert result["image_url"] == IMAGE
    assert warehouse.pixel_verification_passes(result)
    record = stored_record(result)
    assert warehouse.media_is_publishable(record)
    for changes in ({"url": "https://example.invalid/other.jpg"},
                    {"source_url": SOURCE}, {"entity_name": "Tháp Mẫu"},
                    {"provider_entity_id": "Q987654322"}, {"entity_id": "dst:another"},
                    {"identity_binding": None}):
        assert not warehouse.media_is_publishable({**record, **changes})
    assert not stored_record(result, url="https://example.invalid/other.jpg")["verified"]


def test_conflicting_proofs_and_explicit_review_hold_are_not_masked():
    record = stored_record(resolve_fixture())
    proof = record["evidence"]["visual_verification"]
    assert not warehouse.media_is_publishable({**record, "pixel_verification": {**proof, "verdict": "MISMATCH"}})
    assert not warehouse.media_is_publishable({**record, "pixel_verification": {**proof, "publication_authorized": False}})
    assert not warehouse.media_is_publishable({**record, "provenance": {"license": "All rights reserved"}})


def test_media_answer_and_inventory_share_reacquisition_hold(tmp_path, monkeypatch):
    monkeypatch.setattr(warehouse, "MEDIA_INDEX", tmp_path / "index.json")
    record = stored_record(resolve_fixture())
    held = {**record, "media_id": "qa-held-source", "verified": False, "status": "CANDIDATE",
            "manual_source_review": {"publication_authorized": False}}
    engine = ConversationIntelligenceEngine()
    monkeypatch.setattr(engine, "recognition", lambda q: {"entities": [SUBJECT]})
    monkeypatch.setattr(engine, "_answer_scope", lambda *args: {})
    monkeypatch.setattr(engine, "_query_contract", lambda *args: {})

    assert warehouse.upsert_records([record])["changed"] == 1
    answer = engine._verified_media_answer(
        "Ảnh mới nhất của Đồi Mẫu", "MEDIA", ["MEDIA"], [SUBJECT]
    )
    assert answer["data_status"] == "PARTIAL"
    assert answer["media_evidence"][0]["artist"] == "QA fixture author"
    assert answer["media_evidence"][0]["license"] == "CC BY 4.0"
    assert not answer["media_freshness_verified"]

    assert warehouse.upsert_records([held])["changed"] == 1
    assert warehouse.upsert_records([{**held, "manual_source_review": {"publication_authorized": True}}])["blocked"] == 1
    assert warehouse.upsert_records([{**record, "media_id": "qa-reacquired-source"}])["blocked"] == 1
    assert engine._verified_media_answer("Ảnh Đồi Mẫu", "MEDIA", ["MEDIA"], [SUBJECT]) is None
    audit = warehouse.audit_inventory(SUBJECT["name"])
    assert audit["blocked"] == 2
    assert audit["publishable"] == 0


def test_same_original_bytes_remain_held_at_new_urls(tmp_path, monkeypatch):
    monkeypatch.setattr(warehouse, "MEDIA_INDEX", tmp_path / "index.json")
    record = stored_record(resolve_fixture())
    raw = b"synthetic media receipt"

    def with_receipt(row, revision):
        reference = {"original_url": row["url"], "source_revision_url": revision,
                     "bytes": len(raw), "sha1": hashlib.sha1(raw).hexdigest(),
                     "publication_authorized": False}
        receipt = {**reference, "media_id": row["media_id"], "state": "ORIGINAL_BYTES_MATCH_SOURCE",
                   "source_sha1": reference["sha1"], "source_sha1_matches": True,
                   "sha256": hashlib.sha256(raw).hexdigest(), "target_sha": "a" * 40,
                   "identity_verified": False, "freshness_verified": False,
                   "workflow_run_id": 1, "workflow_job_id": 1, "requests": 1, "paid_ai_calls": 0}
        return {**row, "original_file_reference": reference, "original_integrity_receipt": receipt}

    allowed = with_receipt(record, "https://example.invalid/revision-a")
    held = with_receipt({**record, "media_id": "qa-revoked-bytes",
                        "url": "https://example.invalid/other-image.jpg", "source_url": SOURCE,
                        "status": "REVOKED", "verified": False}, "https://example.invalid/revision-b")
    assert warehouse.retained_original_integrity(allowed)
    assert warehouse.retained_original_integrity(held)
    assert warehouse.upsert_records([allowed, held])["changed"] == 2
    assert warehouse.verified_images_for_entity(SUBJECT["entity_id"], SUBJECT["name"])["images"] == []
    assert warehouse.upsert_records([allowed])["blocked"] == 1


def test_concurrent_upserts_preserve_each_revision(tmp_path, monkeypatch):
    path = tmp_path / "index.json"
    monkeypatch.setattr(warehouse, "MEDIA_INDEX", path)
    count = 8
    barrier = Barrier(count, timeout=5)

    def write_record(index):
        barrier.wait()
        return warehouse.upsert_records([{"media_id": f"qa-{index}", "status": "CANDIDATE"}])

    with ThreadPoolExecutor(max_workers=count) as executor:
        assert sum(row["changed"] for row in executor.map(write_record, range(count))) == count
    assert {row["media_id"] for row in json.loads(path.read_text())["records"]} == {
        f"qa-{index}" for index in range(count)
    }


def test_oversized_write_keeps_last_readable_snapshot(tmp_path, monkeypatch):
    path = tmp_path / "index.json"
    path.write_text('{"records": []}', encoding="utf-8")
    monkeypatch.setattr(warehouse, "MEDIA_INDEX", path)
    monkeypatch.setattr(warehouse, "MAX_INDEX_BYTES", 500)
    with pytest.raises(ValueError, match="MEDIA_INDEX_CAPACITY_REVIEW_REQUIRED"):
        warehouse.upsert_records([{"media_id": "qa-large", "description": "x" * 501}])
    assert path.read_text(encoding="utf-8") == '{"records": []}'
