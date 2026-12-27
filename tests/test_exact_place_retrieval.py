"""Only compatible source records may answer scoped questions about places."""
import pytest

from answer_recovery import archipelago_location_question, select_archipelago_location
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


ISLES = {"entity_id": "qa:archipelago-demo", "entity_type": "ARCHIPELAGO", "name": "Quần đảo Đèn Mẫu"}


@pytest.mark.parametrize("prompt", [
    "Quần đảo Đèn Mẫu nằm ở đâu?",
    "Quan dao Den Mau nam tai dau?",
    "Quần đảo Đèn Mẫu thuộc tỉnh, thành phố nào?",
])
def test_archipelago_requires_both_a_named_subject_and_correct_parent(prompt):
    name = ISLES["name"]
    row = claim("qa:archipelago-location", ISLES["entity_id"], name, "topic:01", "GEOGRAPHY",
                f"{name} thuộc TP. Hải Phòng.")
    row.update(related_entity_id="adm:31")
    row["provenance"][0]["related_entity_id"] = "adm:31"
    with offline():
        result = select_archipelago_location(prompt, ISLES, lambda: [row])
        assert result and result["answer"] == row["value"]
        for change in ({"value": name + " không thuộc Hải Phòng."}, {"related_entity_id": "adm:48"},
                       {"value": name + " thuộc tỉnh Hải Phòng."},
                       {"entity": "Đảo Đèn Mẫu"}, {"status": "REVOKED"}, {"publication_authorized": False}):
            assert not select_archipelago_location(prompt, ISLES, lambda: [row | change])


@pytest.mark.parametrize("q", [
    "Đảo Đèn Mẫu nằm ở đâu?",
    "Quần đảo Đèn Mẫu nằm ở đâu và đi bằng gì?",
    "Quần đảo Đèn Mẫu thuộc xã nào?",
    "Quần đảo Đèn Mẫu thuộc tỉnh, thành phố nào trước năm 1975?",
])
def test_narrow_geographic_request_cannot_cover_another_question(q):
    assert not archipelago_location_question(q, ISLES)


COAST = "Có thể tìm hiểu cộng đồng dân cư ven biển nào ở Đà Nẵng?"


def community():
    return claim("qa:fishing", "dst:da-nang", "Đà Nẵng", "topic:17", "PEOPLE",
                 "Làng chài Mẫu có cộng đồng cư dân ven biển.",
                 "https://example.invalid/fishing") | {"question": COAST}


def test_coastal_duplicate_support_checked_individually_in_frozen_review(answer_frozen, monkeypatch):
    one = community()
    two = claim("qa:second", "dst:da-nang", "Đà Nẵng", "topic:17", "PEOPLE", one["value"],
                "https://example.invalid/second") | {"question": COAST}
    with offline():
        for rows in ([one, two], [two, one]):
            result = answer_frozen(COAST, rows)
            assert result["data_status"] == "VERIFIED"
            assert len(result["knowledge_evidence"]) == 2
            assert result["answer"] == one["value"]
            assert set(result["sources"]) == set(one["sources"] + two["sources"])
        conflict = two | {"value": "Thông tin khác về cộng đồng."}
        assert answer_frozen(COAST, [one, conflict])["data_status"] == "UNKNOWN"
        from qa import frozen_answer_scope
        original = frozen_answer_scope.stopped_reference_answer
        def reject_second(item):
            return original(item) if item["sources"] == one["sources"] else None
        monkeypatch.setattr(frozen_answer_scope, "stopped_reference_answer", reject_second)
        assert answer_frozen(COAST, [one, two])["data_status"] == "UNKNOWN"


def test_same_community_request_different_framing_stays_on_original_scope(answer_frozen):
    q = "Nên tìm hiểu cộng đồng dân cư ven biển nào tại Đà Nẵng?"
    row = community()
    with offline():
        answer = answer_frozen(q, [row])
        assert answer["answer"] == row["value"]
        for change in ({"question": "Có làng chài nào ở Đà Nẵng?"}, {"question": COAST + " Giá bao nhiêu?"},
                       {"question": COAST.replace("Đà Nẵng", "Huế")}, {"topic_id": "topic:31"},
                       {"publication_authorized": False}):
            assert row["value"] not in answer_frozen(q, [row | change])["answer"]


def test_landmark_original_approved_title_is_distinct_from_architecture_only(answer_frozen):
    question = "Cầu ngói Thanh Toàn có nét gì nổi bật?"
    row = claim("qa:poi-intro", "poi:thanh-toan-covered-bridge", "Cầu ngói Thanh Toàn", "topic:27",
                "DESTINATION", "Hồ sơ mẫu giới thiệu cây cầu từ góc nhìn kiến trúc.") | {
                    "question": question, "origin_candidate_ids": [7]}
    with offline():
        result = answer_frozen(question, [row])
        assert result["answer"] == row["value"]
        assert result["data_status"] == "VERIFIED"
        assert result["sources"] == row["sources"]
        for change in ({"question": "Kiến trúc cầu có đặc điểm gì?"}, {"domain": "ARCHITECTURE"},
                       {"entity": "Cây cầu khác"}, {"status": "REVOKED"}, {"publication_authorized": False},
                       {"origin_candidate_ids": []}, {"related_entity_id": "qa:other"}):
            assert row["value"] not in answer_frozen(question, [row | change])["answer"]
        assert row["value"] not in answer_frozen(question.replace("?", " và giá vé hôm nay?"), [row])["answer"]
