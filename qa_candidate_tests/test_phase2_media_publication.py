"""Offline Flask entry-point regression for the public image rights decision."""
import json
from unittest.mock import Mock

import pytest

import app as hdvia
import media_warehouse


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


@pytest.mark.parametrize(("license_value", "artist", "source_url", "score", "accepted"), [
    ("CC BY 4.0", "Tác giả QA", "https://example.invalid/source", 95, True),
    ("CC0", None, "https://example.invalid/source", 95, True),
    ("CC BY-NC 4.0", "Tác giả QA", "https://example.invalid/source", 95, False),
    ("CC BY 4.0", "", "https://example.invalid/source", 95, False),
    ("CC BY 4.0", "Tác giả QA", "https://", 95, False),
    ("CC BY 4.0", "Tác giả QA", "https://example.invalid/source", 70, False),
])
def test_journey_research_image_reuses_public_rights_gate(
    monkeypatch, license_value, artist, source_url, score, accepted,
):
    name = "Điểm tập kết giả lập"
    url = "https://example.invalid/fixture.png"
    visual = {"status": "VERIFIED", "score": 95, "verdict": "MATCH",
              "observed_subjects": [name], "contradictions": []}
    result = {"ok": True, "name": name, "image_url": url, "source_url": source_url,
              "artist": artist, "provenance": {"license": license_value}, "visual_verification": visual}
    acquirer = Mock()
    acquirer.acquire.return_value = {"ok": True, "profile": {"representative_image": result}}
    resolver = Mock()
    resolver.verify_known_image.return_value = {"ok": True, "status": "PIXEL_VERIFIED",
                                               "visual_verification": {**visual, "score": score}}
    monkeypatch.setattr(hdvia.OPEN_API_ADAPTER, "live_image_vision", True)
    monkeypatch.setenv("HDVIA_SMART_KNOWLEDGE", "1")
    monkeypatch.setenv("HDVIA_JOURNEY_DEEP_RESEARCH", "1")
    monkeypatch.setattr(hdvia, "SmartKnowledgeAcquirer", Mock(return_value=acquirer))
    monkeypatch.setattr(hdvia, "VerifiedImageResolver", Mock(return_value=resolver))
    monkeypatch.setattr(hdvia, "load_reference_warehouse", lambda: [])

    card, = hdvia._destination_context_for_places([name])
    assert card["image_url"] == (url if accepted else None)
    if accepted:
        assert card["image_artist"] == artist
        assert card["image_source_url"] == source_url and card["image_license"] == license_value
    elif score >= 85:
        resolver.verify_known_image.assert_not_called()


@pytest.fixture
def publication_surfaces(monkeypatch, tmp_path):
    name = "Bản Mẫu"
    url = "https://example.invalid/fixture.jpg"
    source = "https://commons.wikimedia.org/wiki/File:QA_image.jpg"
    proof = {"status": "VERIFIED", "score": 98, "verdict": "MATCH",
             "observed_subjects": [name], "contradictions": []}
    payload = {"ok": True, "name": name, "entity_id": "Q901782223",
               "image_url": url, "source_url": source, "artist": "QA author",
               "provenance": {"license": "CC BY 4.0"}, "visual_verification": proof}
    resolver = Mock()
    resolver.resolve.return_value = payload
    resolver.verify_known_image.return_value = {"ok": True, "visual_verification": proof}
    acquirer = Mock()
    acquirer.acquire.return_value = {"ok": True, "profile": {"representative_image": payload}}
    entity = Mock()
    entity.resolve.return_value = {"canonical_name": name, "confidence": "HIGH"}
    index = tmp_path / "fixture-media-index.json"
    monkeypatch.setattr(media_warehouse, "MEDIA_INDEX", index)
    monkeypatch.setattr(hdvia.OPEN_API_ADAPTER, "live_image_vision", True)
    monkeypatch.setattr(hdvia, "EntityResolver", Mock(return_value=entity))
    monkeypatch.setattr(hdvia, "VerifiedImageResolver", Mock(return_value=resolver))
    monkeypatch.setattr(hdvia, "SmartKnowledgeAcquirer", Mock(return_value=acquirer))
    monkeypatch.setattr(hdvia, "load_reference_warehouse", lambda: [])
    monkeypatch.setenv("HDVIA_SMART_KNOWLEDGE", "1")
    monkeypatch.setenv("HDVIA_JOURNEY_DEEP_RESEARCH", "1")

    def read_surfaces():
        client = hdvia.app.test_client()
        public = client.get("/api/v1/place-image", query_string={"name": name, "lat": 19.321, "lon": 104.234})
        enrich = client.get("/api/v1/knowledge/enrich", query_string={"q": name})
        profile = enrich.get_json()["profile"]
        card, = hdvia._destination_context_for_places([name])
        return (public.status_code, public.get_json()["image_url"], public.get_json()["source_url"],
                (profile["representative_image"] or {}).get("image_url"), card["image_url"])

    return read_surfaces, payload, index


@pytest.mark.parametrize("held_fields", [
    {"status": "REVOKED", "verified": False},
    {"status": "CANDIDATE", "qa_visual_review": {"publication_authorized": False}},
])
def test_exact_provider_hold_applies_across_publication_surfaces(publication_surfaces, held_fields):
    read, payload, index = publication_surfaces
    image, source = payload["image_url"], payload["source_url"]
    assert read() == (200, image, source, image, image)
    held = {"media_id": "media-fixture-hold", "entity_id": "dst:ban-mau",
            "provider_entity_id": payload["entity_id"], "url": "https://example.invalid/crop.jpg",
            "source_url": "https://commons.wikimedia.org/wiki/File%3AQA%20image.jpg", **held_fields}
    index.write_text(json.dumps({"records": [held]}))
    assert read() == (404, None, None, None, None)

    payload["entity_id"] = "Q901782224"
    assert read() == (200, image, source, image, image)
    payload["entity_id"] = held["provider_entity_id"]
    payload["image_url"] = other_image = "https://example.invalid/unrelated.jpg"
    payload["source_url"] = other_source = "https://commons.wikimedia.org/wiki/File:Other.jpg"
    assert read() == (200, other_image, other_source, other_image, other_image)


def test_existing_corrupt_index_holds_only_provider_identified_media(publication_surfaces):
    read, payload, index = publication_surfaces
    index.write_text("{broken")
    assert read() == (404, None, None, None, None)
    payload["entity_id"] = None
    image, source = payload["image_url"], payload["source_url"]
    assert read() == (200, image, source, image, image)

# Regression from real protected Preview: source Artist HTML was rendered literally.
def test_commons_artist_markup_is_plain_credit():
    from image_entity_resolution import VerifiedImageResolver
    page = {"imageinfo": [{"extmetadata": {"Artist": {
        "value": '<a href="//commons.wikimedia.org/wiki/User:Example">Tác giả &amp; Nhóm</a>'
    }}}]}
    assert VerifiedImageResolver._imageinfo(page)["artist"] == "Tác giả & Nhóm"


@pytest.mark.parametrize(("artist", "license_value", "allowed", "expected"), [
    ('<a href="https://example.invalid/author">Tác giả &amp; Nhóm</a>', "CC BY 4.0", True, "Tác giả & Nhóm"),
    ('<a href="https://example.invalid/author"></a>', "CC BY 4.0", False, None),
    ("<script>fake creator</script>", "CC BY 4.0", False, None),
    ("<span>unknown</span>", "CC BY 4.0", False, "unknown"),
    ("<b>&nbsp;</b>", "CC BY 4.0", False, None),
    ("Tác giả giả lập", "CC BY-SA 4.0", True, "Tác giả giả lập"),
    (None, "CC0", True, None),
    ("Tác giả giả lập", "CC BY-NC 4.0", False, "Tác giả giả lập"),
])
def test_public_image_plain_attribution_without_weakening_rights(
    monkeypatch, artist, license_value, allowed, expected,
):
    monkeypatch.setattr(hdvia.OPEN_API_ADAPTER, "live_image_vision", False)
    monkeypatch.setenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "0")
    monkeypatch.setattr(hdvia, "retained_image_reference_blocked", lambda _row: False)
    source = "https://example.invalid/fixture-source"
    image = "https://example.invalid/fixture.png"
    data = hdvia._public_image_payload({
        "ok": True, "name": "Bản Mẫu", "source": "commons_search",
        "image_url": image, "source_url": source, "artist": artist,
        "provenance": {"license": license_value},
    })
    assert data["ok"] is allowed
    assert data["artist"] == expected
    assert data["image_url"] == (image if allowed else None)
    assert data["source_url"] == source
    assert data["provenance"]["license"] == license_value
