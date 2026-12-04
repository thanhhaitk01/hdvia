"""API-level regression tests for the place-image reuse-rights gate."""

import app as hdvia_app


class FakeEntityResolver:
    def __init__(self, _adapter):
        pass

    def resolve(self, name):
        return {"canonical_name": name, "confidence": "HIGH", "wikidata": {"id": "Q1"}}


class FakeImageResolver:
    VERSION = "test-image-resolver"

    def __init__(self, _adapter, result):
        self.result = result

    def resolve(self, name, **_kwargs):
        return {**self.result, "name": name}


def result_for(license_name="CC BY 4.0", image_url="https://images.example.test/photo.jpg",
               source_url="https://commons.wikimedia.org/wiki/File:Photo.jpg",
               image_status="PIXEL_VERIFIED"):
    return {
        "ok": True,
        "name": "Test Landmark",
        "image_url": image_url,
        "source_url": source_url,
        "image_status": image_status,
        "confidence": "HIGH",
        "provenance": {"license": license_name},
        "visual_verification": {
            "status": "VERIFIED", "score": 96, "verdict": "MATCH",
            "observed_subjects": ["Test Landmark"], "contradictions": [],
        },
    }


def call_endpoint(monkeypatch, result, fail_closed="1"):
    monkeypatch.setattr(hdvia_app, "EntityResolver", FakeEntityResolver)
    monkeypatch.setattr(
        hdvia_app, "VerifiedImageResolver",
        lambda adapter: FakeImageResolver(adapter, result),
    )
    monkeypatch.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", fail_closed)
    client = hdvia_app.app.test_client()
    return client.get("/api/v1/place-image?name=Test%20Landmark&lat=15.8&lon=108.3")


def test_place_image_returns_pixel_verified_image_with_reusable_license(monkeypatch):
    response = call_endpoint(monkeypatch, result_for())
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["rights_verified"] is True
    assert payload["image_url"].startswith("https://")


def test_place_image_rejects_noncommercial_license_even_when_pixels_match(monkeypatch):
    response = call_endpoint(monkeypatch, result_for(license_name="CC BY-NC 4.0"))
    assert response.status_code == 404
    payload = response.get_json()
    assert payload["ok"] is False
    assert payload["image_url"] is None
    assert payload["image_status"] == "IMAGE_RIGHTS_REJECTED"
    assert payload["reason"] == "reuse_rights_not_verified"


def test_place_image_rejects_missing_source_page_even_when_pixels_match(monkeypatch):
    response = call_endpoint(monkeypatch, result_for(source_url=""))
    assert response.status_code == 404
    assert response.get_json()["rights_verified"] is False


def test_rights_gate_cannot_be_disabled_with_pixel_fail_open_setting(monkeypatch):
    response = call_endpoint(
        monkeypatch, result_for(license_name="REVIEW_REQUIRED", image_status="SOURCE_VERIFIED"),
        fail_closed="0",
    )
    assert response.status_code == 404
    payload = response.get_json()
    assert payload["ok"] is False
    assert payload["image_url"] is None
    assert payload["reason"] == "reuse_rights_not_verified"


def test_pixel_fail_open_flag_cannot_publish_source_verified_image_with_valid_rights(monkeypatch):
    response = call_endpoint(
        monkeypatch,
        result_for(license_name="CC BY 4.0", image_status="SOURCE_VERIFIED"),
        fail_closed="0",
    )
    assert response.status_code == 404
    payload = response.get_json()
    assert payload["ok"] is False
    assert payload["image_url"] is None
    assert payload["image_status"] == "IMAGE_TRUTH_REJECTED"
    assert payload["reason"] == "pixel_verification_required"


def test_place_image_rejects_non_https_image_url(monkeypatch):
    response = call_endpoint(monkeypatch, result_for(image_url="http://images.example.test/photo.jpg"))
    assert response.status_code == 404
    assert response.get_json()["rights_verified"] is False


def test_place_image_rejects_missing_license_even_when_pixels_match(monkeypatch):
    response = call_endpoint(monkeypatch, result_for(license_name=""))
    assert response.status_code == 404
    payload = response.get_json()
    assert payload["rights_verified"] is False
    assert payload["reason"] == "reuse_rights_not_verified"
