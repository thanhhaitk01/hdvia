from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_curated_media_is_not_rendered_without_pixel_verification():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    start = app.index("def _trusted_representative_media(destination):")
    end = app.index("\ndef _destination_context_for_places(places):", start)
    gate = app[start:end]

    assert "resolver.verify_known_image(" in gate
    assert 'if verified.get("ok"):' in gate
    assert '"status": "PIXEL_VERIFIED"' in gate
    assert '"image_url": None' in gate
    assert '"status": "IMAGE_TRUTH_REJECTED"' in gate
    assert '"status": "SOURCE_VERIFIED"' not in gate
    assert "HDVIA_IMAGE_TRUTH_FAIL_CLOSED" not in gate


def test_disabled_or_unavailable_vision_cannot_fall_back_to_curated_url():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    start = app.index("def _trusted_representative_media(destination):")
    end = app.index("\ndef _destination_context_for_places(places):", start)
    gate = app[start:end]

    rejected = gate.index('"image_url": None')
    assert gate.index("if verified.get(\"ok\"):") < rejected
    assert gate.count("return {**media,") == 2
    assert gate.index('"status": "IMAGE_TRUTH_REJECTED"') > rejected
