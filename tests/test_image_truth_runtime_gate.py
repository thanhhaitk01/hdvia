"""Runtime Image Truth gate regression tests.

These tests isolate the representative-media read gate from external providers.
"""
import app as hdvia_app


def _approved_media(**overrides):
    media = {
        "image_url": "https://images.example.org/hoi-an.jpg",
        "source_url": "https://commons.wikimedia.org/wiki/File:Hoi_An.jpg",
        "license": "CC BY 4.0",
        "status": "PIXEL_VERIFIED",
        "image_status": "PIXEL_VERIFIED",
        "verified": True,
        "visual_verification": {
            "status": "VERIFIED",
            "score": 95,
            "verdict": "MATCH",
            "observed_subjects": ["Japanese Covered Bridge"],
            "contradictions": [],
        },
    }
    media.update(overrides)
    return media


def test_runtime_image_gate_accepts_pixel_verified_reusable_https_media(monkeypatch):
    monkeypatch.setattr(hdvia_app, "media_for_slug", lambda _slug: _approved_media())
    monkeypatch.setattr(hdvia_app.OPEN_API_ADAPTER, "live_image_vision", False)
    result = hdvia_app._trusted_representative_media({"slug": "hoi-an", "name": "Hội An"})
    assert result["status"] == "PIXEL_VERIFIED"
    assert result["image_url"].startswith("https://")


def test_runtime_image_gate_rejects_noncommercial_license(monkeypatch):
    monkeypatch.setattr(
        hdvia_app, "media_for_slug",
        lambda _slug: _approved_media(license="CC BY-NC 4.0"),
    )
    monkeypatch.setattr(hdvia_app.OPEN_API_ADAPTER, "live_image_vision", False)
    assert hdvia_app._trusted_representative_media({"slug": "hoi-an", "name": "Hội An"}) == {}


def test_runtime_image_gate_rejects_non_https_image_url(monkeypatch):
    monkeypatch.setattr(
        hdvia_app, "media_for_slug",
        lambda _slug: _approved_media(image_url="http://images.example.org/hoi-an.jpg"),
    )
    monkeypatch.setattr(hdvia_app.OPEN_API_ADAPTER, "live_image_vision", False)
    assert hdvia_app._trusted_representative_media({"slug": "hoi-an", "name": "Hội An"}) == {}


def test_runtime_image_gate_rejects_non_https_source_url(monkeypatch):
    monkeypatch.setattr(
        hdvia_app, "media_for_slug",
        lambda _slug: _approved_media(source_url="http://commons.wikimedia.org/wiki/File:Hoi_An.jpg"),
    )
    monkeypatch.setattr(hdvia_app.OPEN_API_ADAPTER, "live_image_vision", False)
    assert hdvia_app._trusted_representative_media({"slug": "hoi-an", "name": "Hội An"}) == {}
