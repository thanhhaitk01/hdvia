from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_curated_representative_image_registry_is_complete():
    from media_defaults import REPRESENTATIVE_MEDIA, media_for_slug
    expected = {"ha-noi", "ha-long", "hue", "da-nang", "hoi-an", "my-son", "nha-trang", "da-lat"}
    assert expected.issubset(REPRESENTATIVE_MEDIA)
    for slug in expected:
        media = media_for_slug(slug)
        assert media["image_url"].startswith("https://commons.wikimedia.org/wiki/Special:Redirect/file/")
        assert media["source_url"].startswith("https://commons.wikimedia.org/wiki/File:")
        assert media["license"]
        assert media["artist"]


def test_destination_context_code_surfaces_curated_image_metadata(monkeypatch):
    from unittest.mock import Mock
    import app as hdvia
    destination = {"slug": "hue", "name": "Huế", "region": "Miền Trung",
                   "type": "Điểm đến", "overview": "Dữ kiện mẫu"}
    media = {"image_url": "https://example.invalid/fixture.png",
             "source_url": "https://example.invalid/source",
             "license": "CC BY 4.0", "artist": "Fixture"}
    verify = Mock(return_value={"ok": True, "visual_verification": {
        "status": "VERIFIED", "score": 96, "verdict": "MATCH",
        "observed_subjects": ["Huế"], "contradictions": []}})
    resolver = Mock()
    resolver.verify_known_image = verify
    monkeypatch.setattr(hdvia, "VerifiedImageResolver", lambda adapter: resolver)
    monkeypatch.setattr(hdvia, "media_for_slug", lambda slug: dict(media))
    monkeypatch.setattr(hdvia, "BY_NAME", {"huế": destination})
    monkeypatch.setattr(hdvia, "DESTINATIONS", [destination])
    monkeypatch.setattr(hdvia, "load_reference_warehouse", lambda: [])
    row, = hdvia._destination_context_for_places(["Huế"], allow_live_research=False)
    for field, key in (("image_url", "image_url"), ("image_source_url", "source_url"),
                       ("image_license", "license"), ("image_artist", "artist")):
        assert row[field] == media[key]
    assert row["image_status"] == "PIXEL_VERIFIED"
    assert row["image_verification_required"] is False
    verify.assert_called_once()
    # License denial and visual rejection cannot be bypassed by the UI card.
    monkeypatch.setattr(hdvia, "media_for_slug", lambda slug: dict(media, license="UNKNOWN"))
    rejected, = hdvia._destination_context_for_places(["Huế"], allow_live_research=False)
    assert not rejected["image_url"] and rejected["image_status"] == "LICENSE_REJECTED"
    assert verify.call_count == 1
    monkeypatch.setattr(hdvia, "media_for_slug", lambda slug: dict(media))
    monkeypatch.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "1")
    verify.return_value = {"ok": False, "status": "REJECTED"}
    rejected, = hdvia._destination_context_for_places(["Huế"], allow_live_research=False)
    assert not rejected["image_url"] and rejected["image_status"] == "IMAGE_TRUTH_REJECTED"
    assert rejected["image_verification_required"] is True


def test_journey_template_prefers_curated_image_then_live_fallback():
    # Verify the real client behavior, not an obsolete inline implementation.
    # The Playwright suite additionally checks actual image decoding and DOM.
    import shutil
    import subprocess
    node = shutil.which("node")
    assert node, "Node.js is required to validate the journey image client"
    result = subprocess.run(
        [node, "--test", str(ROOT / "tests/test_journey_image_suggestions.cjs")],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
