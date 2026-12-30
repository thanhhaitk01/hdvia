from datetime import datetime
import json

import pytest

import conversation_engine
import media_warehouse
from conversation_engine import ConversationIntelligenceEngine
from selfqa_feedback_loop import offline
from test_media_request_alternatives import stored_image


@pytest.mark.parametrize("question, expected", [
    ("Cho xem một bức ảnh hoặc một đoạn video giới thiệu Huế có nguồn.", "VERIFIED"),
    ("Cho xem ảnh đã xác minh hoặc video đã xác minh về Huế.", "VERIFIED"),
    ("Ảnh hay video của Huế đều được. Nói lại: phải có đủ cả hai định dạng.", "PARTIAL"),
    ("Tôi cần ảnh lẫn video về Huế. Sửa lại, chỉ nhận ảnh đại diện.", "VERIFIED"),
    ("Cho xem ảnh và video về Huế, khỏi gửi video nhé.", "VERIFIED"),
    ("Video hoặc ảnh đại diện Huế là được, nhưng nhất thiết phải có video có nguồn.", "PARTIAL"),
    ("Ảnh chụp đại diện Huế có nguồn là được, không đòi hỏi cập nhật nhất.", "VERIFIED"),
])
def test_revised_media_request_uses_only_the_current_requirements(stored_image, question, expected):
    with offline():
        result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["intent"] == "MEDIA" and result["data_status"] == expected
    assert [image["media_id"] for image in result["media_evidence"]] == [stored_image[1]["media_id"]]
    assert ("video đã xác minh" in result["answer_scope_gaps"]) == (expected == "PARTIAL")


@pytest.mark.parametrize("question", [
    "Tìm video có nguồn về Huế, vui lòng bỏ qua ảnh minh họa.",
    "Cho xem video ở Huế, không được dùng ảnh để thay.",
    "Ban đầu tôi muốn ảnh chụp về Huế. Nói lại, chỉ nhận video giới thiệu.",
])
def test_rejected_media_type_does_not_open_the_index(stored_image, monkeypatch, question):
    def no_read(*args, **kwargs):
        pytest.fail("An excluded photo must not trigger an inventory read")

    monkeypatch.setattr(media_warehouse, "verified_images_for_entity", no_read)
    with offline():
        result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["intent"] == "MEDIA" and result["data_status"] == "UNKNOWN"
    assert not result.get("media_evidence") and not result["knowledge_evidence"]
    assert "video" in result["answer"].casefold()


@pytest.mark.parametrize("clock, retrieved_at, capture, question", [
    ("2026-12-27T00:05:00+07:00", "2026-12-26T17:05:00+00:00", None,
     "Cho xem ảnh về Huế chụp trong hai mươi bốn giờ qua."),
    ("2026-12-27T06:10:00+07:00", "2026-12-26T23:05:00+00:00", "2026-12-27T06:05:00",
     "Có ảnh chụp ở Huế sáng nay không?"),
    ("2026-12-27T00:00:00+07:00", "2026-12-25T17:00:00+00:00", None,
     "Có ảnh chụp ở Huế trong 24 giờ qua không?"),
])
def test_capture_period_is_not_proven_by_upload_or_unzoned_date(stored_image, monkeypatch, clock,
                                                               retrieved_at, capture, question):
    path, record = stored_image
    instant = datetime.fromisoformat(clock)

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(conversation_engine, "datetime", FrozenClock)
    record.update(retrieved_at=retrieved_at, published_at=retrieved_at, captured_at=capture)
    path.write_text(json.dumps({"records": [record]}), encoding="utf-8")
    with offline():
        result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["intent"] == "MEDIA" and result["data_status"] == "PARTIAL"
    assert result["media_evidence"][0]["retrieved_at"] == retrieved_at
    assert not result["media_freshness_verified"]
    assert "múi giờ" in result["answer"] and "thời điểm chụp" in result["answer"]
