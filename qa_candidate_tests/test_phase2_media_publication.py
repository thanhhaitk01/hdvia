"""Offline Flask entry-point regression for the public image rights decision."""
from unittest.mock import Mock

import pytest

import app as hdvia


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize(("license_value", "artist", "expected_status"), [
    ("CC BY 4.0", "", 404),
    ("CC BY-SA 4.0", "không rõ", 404),
    ("CC BY-SA 4.0", "Tác giả giả lập", 200),
    ("CC0", None, 200),
    ("Public Domain Mark", None, 200),
    ("CC BY-NC 4.0", "Tác giả giả lập", 404),
])
def test_place_image_respects_creator_attribution(monkeypatch, strict, license_value, artist, expected_status):
    monkeypatch.setattr(hdvia.OPEN_API_ADAPTER, "live_image_vision", strict)
    monkeypatch.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "0")
    entity = Mock()
    entity.resolve.return_value = {"canonical_name": "Bản Mẫu", "confidence": "HIGH"}
    monkeypatch.setattr(hdvia, "EntityResolver", Mock(return_value=entity))
    resolver = Mock()
    url = "https://example.invalid/fixture.png"
    resolver.resolve.return_value = {
        "ok": True, "name": "Bản Mẫu", "image_url": url,
        "source": "commons_search", "source_url": "https://example.invalid/fixture-source",
        "artist": artist, "provenance": {"license": license_value},
        "visual_verification": {
            "status": "VERIFIED", "score": 94, "verdict": "MATCH", "observed_subjects": ["Bản Mẫu"],
            "contradictions": [],
        },
    }
    monkeypatch.setattr(hdvia, "VerifiedImageResolver", Mock(return_value=resolver))
    response = hdvia.app.test_client().get(
        "/api/v1/place-image", query_string={"name": "Bản Mẫu", "lat": 19.321, "lon": 104.234}
    )
    body = response.get_json()
    assert response.status_code == expected_status
    assert body["image_url"] == (url if expected_status == 200 else None)
    if expected_status == 200:
        assert body["artist"] == artist and body["provenance"]["license"] == license_value
