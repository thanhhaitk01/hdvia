"""Regression tests for fail-closed media acquisition."""

from pathlib import Path

import json

import media_acquisition as acquisition

ROOT = Path(__file__).resolve().parents[1]


class FakeAdapter:
    def geocode(self, _name):
        return {"ok": False}


class FakeEntityResolver:
    def __init__(self, _adapter):
        pass

    def resolve(self, _name):
        return {"confidence": "HIGH", "wikidata": {"id": "Q1"}}


class MetadataOnlyResolver:
    def __init__(self, _adapter):
        pass

    def resolve(self, name, **_kwargs):
        return {
            "ok": True, "name": name, "image_url": "https://example.test/image.jpg",
            "confidence": "HIGH", "score": 99, "source": "commons_search",
            "image_status": "SOURCE_VERIFIED",
            "visual_verification": {"status": "DISABLED"},
        }


class PixelVerifiedResolver:
    def __init__(self, _adapter):
        pass

    def resolve(self, name, **_kwargs):
        return {
            "ok": True, "name": name, "image_url": "https://example.test/image.jpg",
            "confidence": "HIGH", "score": 99, "source": "commons_search",
            "image_status": "PIXEL_VERIFIED", "source_url": "https://commons.wikimedia.org/wiki/File:Test.jpg",
            "provenance": {"license": "CC BY 4.0"},
            "visual_verification": {
                "status": "VERIFIED", "score": 95, "verdict": "MATCH",
                "observed_subjects": ["requested landmark"], "contradictions": [],
            },
            "evidence": {"reasons": ["exact_title"]},
        }


def test_media_acquisition_rejects_metadata_only_candidates(monkeypatch):
    monkeypatch.setattr(acquisition, "OpenAPIAdapter", FakeAdapter)
    monkeypatch.setattr(acquisition, "EntityResolver", FakeEntityResolver)
    monkeypatch.setattr(acquisition, "VerifiedImageResolver", MetadataOnlyResolver)
    saved = []
    monkeypatch.setattr(acquisition, "upsert_records", lambda rows: saved.extend(rows) or {"changed": len(rows)})
    result = acquisition.run(["Test Place"])
    assert result["verified"] == 0
    assert result["rejected"] == 1
    assert result["pixel_rejected"] == 1
    assert saved == []


def test_media_acquisition_persists_only_pixel_verified_candidates(monkeypatch):
    monkeypatch.setattr(acquisition, "OpenAPIAdapter", FakeAdapter)
    monkeypatch.setattr(acquisition, "EntityResolver", FakeEntityResolver)
    monkeypatch.setattr(acquisition, "VerifiedImageResolver", PixelVerifiedResolver)
    saved = []
    monkeypatch.setattr(acquisition, "upsert_records", lambda rows: saved.extend(rows) or {"changed": len(rows)})
    result = acquisition.run(["Test Place"])
    assert result["verified"] == 1
    assert len(saved) == 1
    assert saved[0]["status"] == "PIXEL_VERIFIED"
    assert saved[0]["verified"] is True


def test_legacy_media_propagation_downgrades_metadata_only_record():
    from continuous_knowledge_media_engine import media_to_legacy
    legacy = media_to_legacy({
        "media_id": "media:legacy", "entity_name": "Chùa Cầu", "url": "https://example.test/a.jpg",
        "verified": True, "confidence": "HIGH",
    })
    assert legacy["status"] == "REFERENCE"
    assert legacy["image_status"] == "LEGACY_UNVERIFIED"
    assert legacy["verified"] is False


def test_legacy_media_propagation_keeps_pixel_verified_record_active():
    from continuous_knowledge_media_engine import media_to_legacy
    legacy = media_to_legacy({
        "media_id": "media:pixel", "entity_name": "Chùa Cầu", "url": "https://example.test/a.jpg",
        "source_url": "https://commons.wikimedia.org/wiki/File:Chua_Cau.jpg",
        "license": "CC BY 4.0", "verified": True, "confidence": "HIGH", "image_status": "PIXEL_VERIFIED",
        "visual_verification": {
            "status": "VERIFIED", "score": 95, "verdict": "MATCH",
            "observed_subjects": ["Japanese Bridge"], "contradictions": [],
        },
    })
    assert legacy["status"] == "ACTIVE"
    assert legacy["image_status"] == "PIXEL_VERIFIED"


def test_legacy_media_warehouse_is_purged_until_pixel_verified():
    index = json.loads((ROOT / "data" / "warehouse" / "media_index.json").read_text(encoding="utf-8"))
    state = json.loads((ROOT / "data" / "acquisition" / "continuous_knowledge_media_state.json").read_text(encoding="utf-8"))
    assert index["records"] == []
    assert not any(key.startswith("media:") or key.startswith("lineage:media:") for key in state.get("fingerprints", {}))



def test_media_acquisition_rejects_noncommercial_license_even_when_pixels_match(monkeypatch):
    class NonCommercialResolver(PixelVerifiedResolver):
        def resolve(self, name, **_kwargs):
            result = super().resolve(name)
            result["provenance"] = {"license": "by-nc"}
            result["source_url"] = "https://openverse.org/image/test"
            return result

    monkeypatch.setattr(acquisition, "OpenAPIAdapter", FakeAdapter)
    monkeypatch.setattr(acquisition, "EntityResolver", FakeEntityResolver)
    monkeypatch.setattr(acquisition, "VerifiedImageResolver", NonCommercialResolver)
    saved = []
    monkeypatch.setattr(acquisition, "upsert_records", lambda rows: saved.extend(rows) or {"changed": len(rows)})
    result = acquisition.run(["Test Place"])
    assert result["verified"] == 0
    assert result["rights_rejected"] == 1
    assert saved == []


def test_media_warehouse_requires_reusable_license_and_source_page():
    from media_warehouse import build_media_record

    visual = {
        "status": "VERIFIED", "score": 95, "verdict": "MATCH",
        "observed_subjects": ["landmark"], "contradictions": [],
    }
    base = {
        "url": "https://images.example.test/photo.jpg",
        "title": "Test landmark", "_source": "commons_search",
        "source_url": "https://commons.wikimedia.org/wiki/File:Test.jpg",
        "license": "CC BY 4.0", "image_status": "PIXEL_VERIFIED",
        "visual_verification": visual,
    }
    good = build_media_record(
        entity_id="Q1", entity_name="Test", candidate=base,
        score=99, confidence="HIGH", evidence={},
    )
    assert good["verified"] is True
    assert good["rights_verified"] is True

    restricted = build_media_record(
        entity_id="Q1", entity_name="Test",
        candidate={**base, "license": "by-nc"},
        score=99, confidence="HIGH", evidence={},
    )
    assert restricted["verified"] is False
    assert restricted["status"] == "CANDIDATE"

    no_source = build_media_record(
        entity_id="Q1", entity_name="Test",
        candidate={**base, "source_url": ""},
        score=99, confidence="HIGH", evidence={},
    )
    assert no_source["verified"] is False



def test_license_policy_allows_attribution_and_share_alike_but_rejects_noncommercial():
    from media_warehouse import license_reuse_allowed

    assert license_reuse_allowed("CC BY 4.0") is True
    assert license_reuse_allowed("by-sa") is True
    assert license_reuse_allowed("CC BY-SA 4.0") is True
    assert license_reuse_allowed("CC0 1.0") is True
    assert license_reuse_allowed("by-nc") is False
    assert license_reuse_allowed("CC BY-NC-SA 4.0") is False
    assert license_reuse_allowed("REVIEW_REQUIRED") is False
    assert license_reuse_allowed("") is False
