"""Curated lookup must enforce the same credit rules as the public image API."""
from unittest.mock import Mock
import pytest
import app as hdvia


@pytest.mark.parametrize("license_name,creator,link", [
    ("CC BY 4.0", None, "https://example.invalid/source"),
    ("CC BY-SA 3.0", "không rõ", "https://example.invalid/source"),
    ("CC BY-SA 4.0", "<script>A</script>", "https://example.invalid/source"),
    ("CC BY 4.0", '<a href="/user"></a>', "https://example.invalid/source"),
    ("CC BY 4.0", "Fixture", ""),
    ("CC0", None, "http://example.invalid/source"),
    ("CC BY-NC 4.0", "Fixture", "https://example.invalid/source"),
], ids=["missing", "unknown", "hidden", "empty", "absent-source", "insecure-source", "restricted"])
def test_curated_credit_refused_before_lookup(monkeypatch, license_name, creator, link):
    record = {"license": license_name, "artist": creator, "source_url": link,
              "image_url": "https://example.invalid/test.jpg"}
    monkeypatch.setattr(hdvia, "media_for_slug", lambda slug: record)
    verifier = Mock()
    verifier.return_value.verify_known_image.return_value = {"ok": False}
    monkeypatch.setattr(hdvia, "VerifiedImageResolver", verifier)
    monkeypatch.setattr(hdvia.OPEN_API_ADAPTER, "live_image_vision", False)
    monkeypatch.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "0")
    result = hdvia._trusted_representative_media({"slug": "test", "name": "QA"})
    assert not result.get("image_url") and result["verification_required"]
    verifier.assert_not_called()


@pytest.mark.parametrize("license_name,creator,want", [
    ("CC BY-SA 4.0", "<b>Nhóm &amp; tác giả</b>", "Nhóm & tác giả"),
    ("CC BY 4.0", "Author", "Author"),
    ("CC0", None, None),
], ids=["html", "plain", "public-domain"])
def test_curated_credit_cleaned_safely(monkeypatch, license_name, creator, want):
    record = {"license": license_name, "artist": creator, "source_url": "https://example.invalid/source",
              "image_url": "https://example.invalid/test.jpg"}
    monkeypatch.setattr(hdvia, "media_for_slug", lambda slug: record)
    verifier = Mock()
    verifier.return_value.verify_known_image.return_value = {"ok": False}
    monkeypatch.setattr(hdvia, "VerifiedImageResolver", verifier)
    monkeypatch.setattr(hdvia.OPEN_API_ADAPTER, "live_image_vision", False)
    monkeypatch.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "0")
    item = hdvia._trusted_representative_media({"slug": "test", "name": "QA"})
    assert item["artist"] == want and record["artist"] == creator
    assert item["image_url"] == record["image_url"] and item["verification_required"]
    monkeypatch.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "1")
    assert not hdvia._trusted_representative_media({"slug": "test", "name": "QA"})["image_url"]
