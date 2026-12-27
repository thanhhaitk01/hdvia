import json

import pytest

import media_warehouse as warehouse
from conversation_engine import ConversationIntelligenceEngine
from self_qa_loop import evaluate_case
from selfqa_feedback_loop import offline
from test_media_truth_publication_gate import visual


@pytest.fixture
def stored_image(tmp_path, monkeypatch):
    path = tmp_path / "media.json"
    monkeypatch.setattr(warehouse, "MEDIA_INDEX", path)
    record = warehouse.build_media_record(
        entity_id="dst:hue", entity_name="Huế",
        candidate={"url": "https://example.invalid/render.jpg", "source_url": "https://example.invalid/record",
                   "license": "CC BY 4.0", "artist": "QA fixture", "title": "Ảnh mô phỏng",
                   "retrieved_at": "2026-12-26T12:00:00+00:00"},
        score=95, confidence="HIGH", evidence={"visual_verification": visual(observed_subjects=["Huế"])},
    )
    assert warehouse.media_is_publishable(record)
    path.write_text(json.dumps({"records": [record]}), encoding="utf-8")
    return path, record


@pytest.mark.parametrize("question, expected", [
    ("Ảnh hoặc video đại diện nào xác thực đúng Huế và có nguồn rõ ràng?", "VERIFIED"),
    ("Video hoặc ảnh chụp đại diện nào xác thực đúng Huế và có nguồn rõ ràng?", "VERIFIED"),
    ("Ảnh hay video đại diện nào có nguồn rõ ràng về Huế?", "VERIFIED"),
    ("Ảnh đại diện hoặc một video giới thiệu nào có nguồn rõ ràng về Huế?", "VERIFIED"),
    ("Video giới thiệu hoặc hình ảnh đại diện nào đã kiểm chứng về Huế?", "VERIFIED"),
    ("Ảnh và video đại diện nào xác thực đúng Huế và có nguồn rõ ràng?", "PARTIAL"),
    ("Ảnh / video đại diện nào xác thực đúng Huế và có nguồn rõ ràng?", "PARTIAL"),
    ("Không cần video, cho xem ảnh đại diện đã kiểm chứng về Huế?", "VERIFIED"),
    ("Chỉ cần ảnh đại diện ở Huế, video đã có rồi.", "VERIFIED"),
    ("Không chỉ ảnh mà còn video đã kiểm chứng về Huế, có nguồn nào?", "PARTIAL"),
    ("Chỉ cần video hoặc ảnh đã kiểm chứng về Huế, có nguồn nào?", "VERIFIED"),
    ("Chỉ cần video giới thiệu hoặc ảnh đại diện đã kiểm chứng về Huế?", "VERIFIED"),
    ("Ảnh hoặc video về Huế, nhưng cần cả ảnh và video đã xác minh?", "PARTIAL"),
])
def test_media_choice_does_not_turn_an_alternative_into_a_requirement(stored_image, question, expected):
    with offline():
        result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["intent"] == "MEDIA" and result["data_status"] == expected
    assert len(result["media_evidence"]) == 1
    assert result["knowledge_evidence"][0]["claim_key"] == "STORED_VERIFIED_IMAGE"
    assert result["knowledge_evidence"][0]["source_urls"] == [stored_image[1]["source_url"]]
    assert ("video đã xác minh" in result["answer_scope_gaps"]) == (expected == "PARTIAL")
    assert ("Chưa xác nhận video" in result["answer"]) == (expected == "PARTIAL")


@pytest.mark.parametrize("question", [
    "Video đại diện nào đã xác minh ở Huế?",
    "Không cần ảnh, chỉ cần video đại diện đã xác minh ở Huế.",
    "Tôi cần video đại diện về Huế, không phải ảnh.",
    "Ở Huế có video nào được xác minh? Đừng dùng ảnh thay thế.",
    "Không cần video hoặc ảnh đại diện về Huế.",
    "Chỉ cần video ở Huế, ảnh cũ đã có rồi.",
])
def test_video_only_or_excluded_image_does_not_read_the_photo_index(stored_image, monkeypatch, question):
    def unexpected(*_):
        pytest.fail("An excluded image request consulted the photo inventory")

    monkeypatch.setattr(warehouse, "verified_images_for_entity", unexpected)
    with offline():
        result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["intent"] == "MEDIA" and result["data_status"] == "UNKNOWN"
    assert not result.get("media_evidence") and not result["knowledge_evidence"]


@pytest.mark.parametrize("reason", ["wrong_identity", "revoked", "candidate", "restricted", "corrupt", "missing"])
def test_either_media_type_still_requires_an_eligible_photo(stored_image, reason):
    path, record = stored_image
    changes = {"wrong_identity": {"entity_id": "dst:da-nang"}, "revoked": {"status": "REVOKED"},
               "candidate": {"status": "CANDIDATE", "verified": False}, "restricted": {"license": "CC BY-NC 4.0"}}
    if reason == "missing":
        path.unlink()
    elif reason == "corrupt":
        path.write_text("{bad", encoding="utf-8")
    else:
        path.write_text(json.dumps({"records": [{**record, **changes[reason]}]}), encoding="utf-8")
    with offline():
        result = ConversationIntelligenceEngine().answer("Ảnh hoặc video nào đã xác minh về Huế?",
                                                          allow_inline_research=False)
    assert result["data_status"] == "UNKNOWN" and not result.get("media_evidence")
    assert not result["knowledge_evidence"]


def test_recent_photo_needs_more_than_a_retrieval_date(stored_image):
    question = "Ảnh hoặc video đại diện mới nhất có nguồn đáng tin về Huế là gì?"
    with offline():
        result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["data_status"] == "PARTIAL" and not result["media_freshness_verified"]
    assert result["answer_scope_gaps"] == ["thời điểm chụp và ảnh cập nhật nhất"]
    assert not evaluate_case(question, "MEDIA", result)["ok"]
    for clue in ("ngày chụp", "ngày đăng", "phạm vi so sánh", "thời điểm kiểm"):
        assert clue in result["answer"]
