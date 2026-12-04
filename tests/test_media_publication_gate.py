from pathlib import Path

from media_warehouse import media_is_publishable, pixel_verification_passes
from continuous_knowledge_media_engine import media_to_legacy

ROOT = Path(__file__).resolve().parents[1]


def _pixel():
    return {
        "status": "VERIFIED",
        "score": 96,
        "verdict": "MATCH",
        "observed_subjects": ["Imperial City of Hue"],
        "contradictions": [],
    }


def _record(**overrides):
    row = {
        "verified": True,
        "url": "https://images.example.org/hue.jpg",
        "source_url": "https://commons.wikimedia.org/wiki/File:Hue.jpg",
        "license": "CC BY-SA 2.0",
        "evidence": {"visual_verification": _pixel()},
    }
    row.update(overrides)
    return row


def test_media_publication_requires_pixel_verified_reusable_https_record():
    assert pixel_verification_passes({"visual_verification": _pixel()})
    assert media_is_publishable(_record())


def test_metadata_confidence_without_pixel_evidence_is_not_publishable():
    row = _record(evidence={"reasons": ["title_match", "wikidata_p18"]})
    assert not pixel_verification_passes(row)
    assert not media_is_publishable(row)
    assert media_to_legacy(row)["status"] == "REFERENCE"


def test_noncommercial_or_unknown_license_is_not_publishable():
    assert not media_is_publishable(_record(license="by-nc"))
    assert not media_is_publishable(_record(license="REVIEW_REQUIRED"))


def test_http_image_or_source_is_not_publishable():
    assert not media_is_publishable(_record(url="http://images.example.org/hue.jpg"))
    assert not media_is_publishable(_record(source_url="http://commons.wikimedia.org/wiki/File:Hue.jpg"))


def test_live_place_image_endpoint_uses_shared_publication_gate():
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "if not media_is_publishable(publish_candidate):" in app
    assert "if live_image.get(\"ok\") and media_is_publishable(live_media_candidate):" in app
    assert 'verified["status"] = "PIXEL_VERIFICATION_REQUIRED"' in app

def test_legacy_metadata_only_media_is_quarantined_in_committed_warehouse():
    media_index = __import__("json").loads(
        (ROOT / "data" / "warehouse" / "media_index.json").read_text(encoding="utf-8")
    )
    legacy = __import__("json").loads(
        (ROOT / "data" / "warehouse" / "auto_seed.json").read_text(encoding="utf-8")
    )["legacy"]["media"]
    assert all(row.get("status") == "CANDIDATE" and row.get("verified") is False for row in media_index["records"])
    assert all(row.get("status") == "REFERENCE" for row in legacy)
