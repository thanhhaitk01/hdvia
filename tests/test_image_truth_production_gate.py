"""Production Image Truth gate regression tests."""
import app as hdvia_app
from media_warehouse import license_reuse_allowed


def _media(**overrides):
    value = {
        "image_url": "https://images.example.org/hue.jpg",
        "source_url": "https://commons.wikimedia.org/wiki/File:Hue.jpg",
        "license": "CC BY-SA 2.0",
    }
    value.update(overrides)
    return value


def _vision(**overrides):
    visual = {
        "status": "VERIFIED",
        "score": 95,
        "verdict": "MATCH",
        "observed_subjects": ["Imperial City of Hue"],
        "contradictions": [],
    }
    visual.update(overrides)
    return {"ok": True, "visual_verification": visual}


def _patch(monkeypatch, media, result):
    monkeypatch.setattr(hdvia_app, "media_for_slug", lambda _slug: media)

    class Resolver:
        def __init__(self, _adapter):
            pass

        def verify_known_image(self, *_args, **_kwargs):
            return result

    monkeypatch.setattr(hdvia_app, "VerifiedImageResolver", Resolver)


def test_production_gate_accepts_only_pixel_verified_reusable_media(monkeypatch):
    _patch(monkeypatch, _media(), _vision())
    result = hdvia_app._trusted_representative_media({"slug": "hue", "name": "Huế"})
    assert result["status"] == "PIXEL_VERIFIED"
    assert result["verification_required"] is False
    assert result["image_url"].startswith("https://")


def test_production_gate_rejects_metadata_only_source_verified_fallback(monkeypatch):
    _patch(
        monkeypatch,
        _media(),
        {"ok": False, "status": "VISION_DISABLED", "visual_verification": {"status": "DISABLED"}},
    )
    assert hdvia_app._trusted_representative_media({"slug": "hue", "name": "Huế"}) == {}


def test_production_gate_rejects_noncommercial_license(monkeypatch):
    _patch(monkeypatch, _media(license="CC BY-NC 4.0"), _vision())
    assert hdvia_app._trusted_representative_media({"slug": "hue", "name": "Huế"}) == {}


def test_production_gate_rejects_http_image_and_source_urls(monkeypatch):
    _patch(monkeypatch, _media(image_url="http://images.example.org/hue.jpg"), _vision())
    assert hdvia_app._trusted_representative_media({"slug": "hue", "name": "Huế"}) == {}
    _patch(monkeypatch, _media(source_url="http://commons.wikimedia.org/wiki/File:Hue.jpg"), _vision())
    assert hdvia_app._trusted_representative_media({"slug": "hue", "name": "Huế"}) == {}


def test_production_gate_rejects_weak_or_contradictory_pixel_evidence(monkeypatch):
    _patch(monkeypatch, _media(), _vision(score=84))
    assert hdvia_app._trusted_representative_media({"slug": "hue", "name": "Huế"}) == {}
    _patch(monkeypatch, _media(), _vision(contradictions=["wrong city"]))
    assert hdvia_app._trusted_representative_media({"slug": "hue", "name": "Huế"}) == {}


def test_license_policy_accepts_cc_by_and_cc_by_sa_versions():
    assert license_reuse_allowed("CC BY 4.0")
    assert license_reuse_allowed("CC BY-SA 2.0")
    assert license_reuse_allowed("CC0")


def test_license_policy_rejects_nc_nd_and_unknown():
    assert not license_reuse_allowed("CC BY-NC 4.0")
    assert not license_reuse_allowed("CC BY-ND 4.0")
    assert not license_reuse_allowed("REVIEW_REQUIRED")


def test_curated_media_metadata_is_not_labeled_as_verified():
    from media_defaults import media_for_slug

    for slug in ("ha-noi", "hue", "da-nang", "hoi-an"):
        record = media_for_slug(slug)
        assert record
        assert record["status"] == "PIXEL_VERIFICATION_REQUIRED"
