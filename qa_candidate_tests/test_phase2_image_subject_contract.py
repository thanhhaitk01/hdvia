import json
from unittest.mock import MagicMock, Mock

import pytest

import ai_gateway
import media_acquisition
import media_warehouse
from image_entity_resolution import VerifiedImageResolver


def vision_result(observations, **overrides):
    return {
        "ok": True, "result": {"analysis": {
            "match_score": 96, "verdict": "MATCH", "observed_subjects": observations,
            "location_cues": [], "contradictions": [], **overrides,
        }},
    }


@pytest.mark.parametrize(("observations", "overrides"), [
    (["Bến Mẫu và hàng cột gỗ bên lối đi"], {}),
    (["Bến Mẫu và bậc đá cạnh hàng rào."], {"primary_subject": "Bến Mẫu"}),
    (["Sample Pier and stone steps beside the walkway"], {}),
    (["Bến Mẫu"], {"primary_subject": "Bến Mẫu", "scene_description": "Cầu gỗ phía bên phải"}),
])
def test_vision_accepts_exact_identity_with_separate_or_guarded_scene_detail(observations, overrides):
    adapter = Mock()
    adapter.verify_image.return_value = vision_result(observations, **overrides)
    receipt = VerifiedImageResolver(adapter).verify_known_image(
        "https://example.invalid/fixture.png", "Bến Mẫu",
        entity={"wikidata": {"id": "Q9865421", "label": "Bến Mẫu", "aliases": ["Sample Pier"]}},
    )
    assert receipt["ok"]
    assert receipt["visual_verification"]["observed_subjects"] == observations
    assert media_warehouse.pixel_verification_passes(receipt)


@pytest.mark.parametrize(("observations", "overrides"), [
    (["Bến Mầu và hàng cột gỗ bên lối đi"], {}),
    (["Bến Mẫu Tây và hàng cột gỗ bên lối đi"], {}),
    (["Khu vực gần Bến Mẫu và hàng cột gỗ"], {}),
    (["Bến Mẫu và Bến Mầu"], {}),
    (["Bến Mẫu và Hàng Cột Gỗ"], {}),
    (["Bến Mẫu và hàng cột gỗ ở Bến Mầu"], {}),
    (["Bến Mẫu và hàng cột gỗ bên lối đi xuống Bến Mầu"], {}),
    (["Bến Mẫu và lan can gỗ", "Bến Mầu"], {}),
    (["Bến Mẫu"], {"primary_subject": "Bến Mầu"}),
    (["Bến Mầu"], {"primary_subject": "Bến Mẫu"}),
    (["Bến Mẫu"], {"primary_subject": None}),
    (["Bến Mẫu và hàng cột gỗ"], {"contradictions": ["địa điểm không phù hợp"]}),
])
def test_vision_holds_similar_names_conflicting_primary_and_unbounded_prose(observations, overrides):
    adapter = Mock()
    adapter.verify_image.return_value = vision_result(observations, **overrides)
    receipt = VerifiedImageResolver(adapter).verify_known_image(
        "https://example.invalid/fixture.png", "Bến Mẫu",
        entity={"wikidata": {"id": "Q9865421", "label": "Bến Mẫu"}},
    )
    assert not receipt["ok"]
    assert not media_warehouse.pixel_verification_passes(receipt)


def test_acquisition_retains_exact_local_subject_with_descriptor(monkeypatch, tmp_path):
    adapter = Mock(live_image_vision=True)
    adapter.geocode.return_value = {"ok": False}
    adapter.wikidata_entity.return_value = {"ok": False}
    adapter.openverse_image.return_value = {"data": {"results": []}}
    adapter.image.return_value = {"data": {"query": {"pages": {
        "1": {"title": "File:Sa Pa fixture.png", "imageinfo": [{
            "url": "https://example.invalid/qa.png",
            "extmetadata": {"LicenseShortName": {"value": "CC BY 4.0"},
                            "Artist": {"value": "QA fixture creator"}},
        }]},
    }}}}
    provider = Mock()
    provider.resolve.return_value = {"confidence": "HIGH", "wikidata": {"id": "Q9865421", "label": "Sa Pa"}}
    adapter.verify_image.return_value = vision_result(["Sa Pa và hàng cột gỗ bên lối đi"])
    monkeypatch.setattr(media_acquisition, "OpenAPIAdapter", Mock(return_value=adapter))
    monkeypatch.setattr(media_acquisition, "EntityResolver", Mock(return_value=provider))
    monkeypatch.setattr(media_warehouse, "MEDIA_INDEX", tmp_path / "warehouse.json")
    stats = media_acquisition.run(["Sa Pa"])
    assert stats["verified"] == 1
    assert stats["errors"] == []
    result = media_warehouse.verified_images_for_entity("dst:sapa", "Sa Pa")
    assert [row["url"] for row in result["images"]] == ["https://example.invalid/qa.png"]


def test_vision_provider_schema_separates_identity_and_description(monkeypatch):
    monkeypatch.setenv("HDVIA_TEST_SYNTHETIC_VISION_KEY", "test-key")
    provider = ai_gateway.AIProvider(
        "gemini", "https://example.invalid/v1", "HDVIA_TEST_SYNTHETIC_VISION_KEY",
        "HDVIA_TEST_SYNTHETIC_VISION_MODEL", "fixture-model", enabled=True,
    )
    img_response = MagicMock()
    img_response.__enter__.return_value.read.return_value = b"synthetic fixture bytes"
    img_response.__enter__.return_value.headers.get_content_type.return_value = "image/png"
    model_response = MagicMock()
    analysis = vision_result(["Bến Mẫu"], primary_subject="Bến Mẫu", scene_description="Một lối đi")["result"]["analysis"]
    model_text = json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(analysis)}]}}]})
    model_response.__enter__.return_value.read.return_value = model_text.encode()
    opened = Mock(side_effect=[img_response, model_response])
    monkeypatch.setattr(ai_gateway.urllib.request, "urlopen", opened)
    result = provider.analyze_image("https://example.invalid/fixture.png", entity_name="Bến Mẫu")
    assert result["analysis"] == analysis
    request_body = json.loads(opened.call_args_list[1].args[0].data)
    schema = request_body["generationConfig"]["responseSchema"]
    assert {"primary_subject", "scene_description", "observed_subjects"} <= set(schema["required"])
    assert schema["properties"]["observed_subjects"]["items"] == {"type": "STRING"}
    assert request_body["systemInstruction"]["parts"][0]["text"]
    assert json.loads(request_body["contents"][0]["parts"][0]["text"])["target"] == "Bến Mẫu"


@pytest.mark.parametrize("image_url", [
    "https://",
    "http://example.invalid/fixture.png",
    "https://example.invalid:444/fixture.png",
])
def test_unusable_curated_image_reference_never_reaches_vision(image_url):
    adapter = Mock()
    adapter.verify_image.return_value = vision_result(["Bến Mẫu"])
    receipt = VerifiedImageResolver(adapter).verify_known_image(image_url, "Bến Mẫu")
    assert not receipt["ok"]
    adapter.verify_image.assert_not_called()


@pytest.mark.parametrize(("image", "source"), [
    ("https://", "https://example.invalid/fixture-source"),
    ("https://example.invalid/fixture.png", "https://"),
    ("https://example.invalid/fixture.png", "http://example.invalid/fixture-source"),
])
def test_resolver_excludes_candidate_without_usable_references(image, source):
    adapter = Mock(live_image_vision=True)
    adapter.image.return_value = {"data": {"query": {"pages": {}}}}
    adapter.openverse_image.return_value = {"data": {"results": [{
        "thumbnail": image, "foreign_landing_url": source, "title": "Bến Mẫu",
        "description": "Bến Mẫu", "license": "cc-by", "creator": "QA Fixture",
    }]}}
    adapter.verify_image.return_value = vision_result(["Bến Mẫu"])
    result = VerifiedImageResolver(adapter).resolve("Bến Mẫu")
    assert not result["ok"] and result["reason"] == "no_verified_candidate"
    adapter.verify_image.assert_not_called()
