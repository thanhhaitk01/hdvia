import json
from pathlib import Path

import self_qa_engine as qa


def test_research_memory_is_checked_against_its_own_schema(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "research_memory.jsonl"
    path.parent.mkdir(parents=True)
    row = {
        "memory_id": "rm:test",
        "question": "Thời tiết Huế hôm nay thế nào?",
        "domain": "WEATHER",
        "decision": "ESCALATE",
        "source_stats": {"source_count": 0, "source_families": 0, "status": "LIVE_UNAVAILABLE"},
        "observed_at": "2026-12-01T00:00:00Z",
        "version": "2.4.0",
    }
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    result = qa.audit_research_memory(path)
    assert result["passed"] is True
    assert result["records"] == 1
    assert result["failed_records"] == 0


def test_malformed_research_memory_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "research_memory.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"memory_id": "rm:bad", "question": "Q"}) + "\n", encoding="utf-8")
    result = qa.audit_research_memory(path)
    assert result["passed"] is False
    assert result["failed_records"] == 1
    assert "decision" in result["errors"][0]["missing"]

def test_media_index_rejects_legacy_verified_metadata_only_record(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "media_index.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"records": [{
        "media_id": "media:legacy", "verified": True, "status": "VERIFIED",
        "confidence": "HIGH", "score": 99,
    }]}), encoding="utf-8")
    result = qa.audit_media_index(path)
    assert result["passed"] is False
    assert result["failed_records"] == 1
    assert result["errors"][0]["error"] == "verified_without_pixel_or_reuse_rights_evidence"


def test_media_index_accepts_only_pixel_verified_records(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "media_index.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"records": [{
        "media_id": "media:pixel", "verified": True, "status": "PIXEL_VERIFIED",
        "image_status": "PIXEL_VERIFIED", "url": "https://images.example.test/a.jpg",
        "source_url": "https://commons.wikimedia.org/wiki/File:A.jpg", "license": "CC BY 4.0",
        "visual_verification": {
            "status": "VERIFIED", "score": 95, "verdict": "MATCH",
            "observed_subjects": ["Japanese Bridge"], "contradictions": [],
        },
    }]}), encoding="utf-8")
    result = qa.audit_media_index(path)
    assert result["passed"] is True
    assert result["failed_records"] == 0

def test_auto_seed_does_not_allow_active_media_without_pixel_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "auto_seed.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"legacy": {"media": [{
        "media_id": "media:legacy", "status": "ACTIVE", "verified": True,
        "confidence": "HIGH",
    }]}}), encoding="utf-8")
    result = qa.audit_auto_seed_media(path)
    assert result["passed"] is False
    assert result["failed_records"] == 1


def test_auto_seed_accepts_active_media_with_pixel_evidence(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "auto_seed.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"legacy": {"media": [{
        "media_id": "media:pixel", "status": "ACTIVE", "verified": True,
        "image_status": "PIXEL_VERIFIED", "url": "https://images.example.test/a.jpg",
        "source": "https://commons.wikimedia.org/wiki/File:A.jpg", "license": "CC BY 4.0",
        "visual_verification": {
            "status": "VERIFIED", "score": 95, "verdict": "MATCH",
            "observed_subjects": ["Japanese Bridge"], "contradictions": [],
        },
    }]}}), encoding="utf-8")
    result = qa.audit_auto_seed_media(path)
    assert result["passed"] is True
    assert result["failed_records"] == 0



def test_media_index_rejects_pixel_match_without_reusable_license(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "media_index.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"records": [{
        "media_id": "media:nc", "verified": True, "status": "PIXEL_VERIFIED",
        "image_status": "PIXEL_VERIFIED", "url": "https://images.example.test/a.jpg",
        "source_url": "https://openverse.org/image/a", "license": "by-nc",
        "visual_verification": {
            "status": "VERIFIED", "score": 95, "verdict": "MATCH",
            "observed_subjects": ["landmark"], "contradictions": [],
        },
    }]}), encoding="utf-8")
    result = qa.audit_media_index(path)
    assert result["passed"] is False
    assert result["failed_records"] == 1
