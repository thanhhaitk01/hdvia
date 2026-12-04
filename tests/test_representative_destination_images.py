from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_legacy_representative_photo_registry_is_disabled():
    from media_defaults import REPRESENTATIVE_MEDIA, media_for_slug

    # Old curated photos included confirmed destination mismatches.
    assert REPRESENTATIVE_MEDIA == {}
    for slug in ("ha-noi", "hue", "da-nang", "hoi-an", "ha-long", "my-son", "nha-trang", "da-lat"):
        assert media_for_slug(slug) == {}


def test_destination_context_does_not_surface_legacy_representative_photos():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "media=_trusted_representative_media(d)" in app
    assert '"image_url":media.get("image_url")' in app
    assert "def _destination_with_verified_media(destination):" in app
    assert 'item["image_url"]=media.get("image_url") if media.get("status") == "PIXEL_VERIFIED" else None' in app


def test_journey_template_keeps_live_fallback_behind_pixel_truth_gate():
    html = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert "data-image-url" in html
    assert "if(!applyImage({image_url:node.dataset.imageUrl" in html
    assert "fetchLive()" in html
    assert "node.dataset.liveFallbackTried" in html
    assert "if(imageStatus !== 'PIXEL_VERIFIED') return false" in html



def test_media_for_slug_uses_only_pixel_verified_reusable_exact_destination_records(tmp_path, monkeypatch):
    import json
    import media_defaults

    index = tmp_path / "media_index.json"
    valid_visual = {
        "status": "VERIFIED", "score": 96, "verdict": "MATCH",
        "observed_subjects": ["Hoi An ancient town"], "contradictions": [],
    }
    rows = [
        {
            "media_id": "good", "entity_name": "Phố cổ Hội An",
            "url": "https://images.example.test/hoi-an.jpg",
            "source_url": "https://commons.wikimedia.org/wiki/File:Hoi_An.jpg",
            "license": "CC BY 4.0", "verified": True,
            "status": "PIXEL_VERIFIED", "image_status": "PIXEL_VERIFIED",
            "visual_verification": valid_visual, "score": 96,
        },
        {
            "media_id": "wrong", "entity_name": "Hà Nội",
            "url": "https://images.example.test/ha-noi.jpg",
            "source_url": "https://commons.wikimedia.org/wiki/File:Ha_Noi.jpg",
            "license": "CC BY 4.0", "verified": True,
            "status": "PIXEL_VERIFIED", "image_status": "PIXEL_VERIFIED",
            "visual_verification": valid_visual, "score": 99,
        },
        {
            "media_id": "unverified", "entity_name": "Phố cổ Hội An",
            "url": "https://images.example.test/unverified.jpg",
            "source_url": "https://commons.wikimedia.org/wiki/File:Other.jpg",
            "license": "CC BY 4.0", "verified": True,
            "status": "VERIFIED", "image_status": "SOURCE_VERIFIED",
            "visual_verification": {"status": "DISABLED"}, "score": 100,
        },
        {
            "media_id": "noncommercial", "entity_name": "Phố cổ Hội An",
            "url": "https://images.example.test/noncommercial.jpg",
            "source_url": "https://openverse.org/image/noncommercial",
            "license": "by-nc", "verified": True,
            "status": "PIXEL_VERIFIED", "image_status": "PIXEL_VERIFIED",
            "visual_verification": valid_visual, "score": 100,
        },
    ]
    index.write_text(json.dumps({"records": rows}), encoding="utf-8")
    monkeypatch.setattr(media_defaults, "MEDIA_INDEX", index)

    result = media_defaults.media_for_slug("hoi-an")
    assert result["media_id"] == "good"
    assert result["status"] == "PIXEL_VERIFIED"
    assert result["verified"] is True


def test_media_for_slug_returns_empty_when_only_wrong_or_unverified_images_exist(tmp_path, monkeypatch):
    import json
    import media_defaults

    index = tmp_path / "media_index.json"
    index.write_text(json.dumps({"records": [{
        "media_id": "old-hue", "entity_name": "Hà Nội",
        "url": "https://images.example.test/hue.jpg",
        "source_url": "https://commons.wikimedia.org/wiki/File:wrong.jpg",
        "license": "CC BY 4.0", "verified": True,
        "status": "PIXEL_VERIFIED", "image_status": "PIXEL_VERIFIED",
        "visual_verification": {
            "status": "VERIFIED", "score": 99, "verdict": "MATCH",
            "observed_subjects": ["Hanoi"], "contradictions": [],
        },
    }]}), encoding="utf-8")
    monkeypatch.setattr(media_defaults, "MEDIA_INDEX", index)
    assert media_defaults.media_for_slug("hue") == {}
