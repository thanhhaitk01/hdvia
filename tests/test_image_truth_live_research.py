"""Image Truth contract for answer-time live research image discoveries."""
import app as hdvia_app


def _live_image(**overrides):
    image = {
        "image_url": "https://images.example.org/hoi-an.jpg",
        "source_url": "https://commons.wikimedia.org/wiki/File:Hoi_An.jpg",
        "confidence": "HIGH",
        "provenance": {"license": "CC BY 4.0", "artist": "Photographer"},
    }
    image.update(overrides)
    return image


def _pixel_match(**overrides):
    verification = {
        "ok": True,
        "status": "PIXEL_VERIFIED",
        "visual_verification": {
            "status": "VERIFIED",
            "score": 95,
            "verdict": "MATCH",
            "observed_subjects": ["Japanese Covered Bridge"],
            "contradictions": [],
        },
    }
    verification.update(overrides)
    return verification


def test_live_research_image_requires_pixel_match_and_reusable_rights():
    assert hdvia_app._live_research_image_is_publishable(_live_image(), _pixel_match())


def test_live_research_image_rejects_noncommercial_license():
    image = _live_image(provenance={"license": "CC BY-NC 4.0"})
    assert not hdvia_app._live_research_image_is_publishable(image, _pixel_match())


def test_live_research_image_rejects_missing_or_insecure_source():
    image = _live_image(source_url="http://commons.wikimedia.org/wiki/File:Hoi_An.jpg")
    assert not hdvia_app._live_research_image_is_publishable(image, _pixel_match())


def test_live_research_image_rejects_source_verified_without_pixel_proof():
    verification = _pixel_match(status="SOURCE_VERIFIED")
    assert not hdvia_app._live_research_image_is_publishable(_live_image(), verification)


def test_live_research_image_rejects_visual_contradictions():
    verification = _pixel_match(visual_verification={
        "status": "VERIFIED", "score": 99, "verdict": "MATCH",
        "observed_subjects": ["Japanese Covered Bridge"],
        "contradictions": ["Wrong landmark"],
    })
    assert not hdvia_app._live_research_image_is_publishable(_live_image(), verification)
def test_live_research_image_rejects_malformed_visual_evidence():
    verification = _pixel_match(visual_verification=["not", "an", "evidence", "object"])
    assert not hdvia_app._live_research_image_is_publishable(_live_image(), verification)


def test_live_research_image_rejects_missing_license():
    image = _live_image(provenance={})
    assert not hdvia_app._live_research_image_is_publishable(image, _pixel_match())


def test_live_research_image_rejects_low_candidate_confidence():
    image = _live_image(confidence="MEDIUM")
    assert not hdvia_app._live_research_image_is_publishable(image, _pixel_match())


def test_live_research_image_rejects_insecure_image_url():
    image = _live_image(image_url="http://images.example.org/hoi-an.jpg")
    assert not hdvia_app._live_research_image_is_publishable(image, _pixel_match())


def test_live_research_image_rejects_vision_failure():
    verification = {"ok": False, "status": "VISION_UNAVAILABLE"}
    assert not hdvia_app._live_research_image_is_publishable(_live_image(), verification)
