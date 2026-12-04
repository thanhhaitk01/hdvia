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
