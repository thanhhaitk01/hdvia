import media_acquisition as acquisition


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
            "image_status": "PIXEL_VERIFIED",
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
