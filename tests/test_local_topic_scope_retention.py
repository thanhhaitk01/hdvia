"""Retain the requested locality and scope even with no matching public fact."""
import pytest

from selfqa_feedback_loop import offline
from test_retrieval_scope_provenance import answer_with_fixture
from test_reviewed_answer_scopes import claim


@pytest.mark.parametrize("stopped", [True, False])
def test_people_or_community_gap_retains_locality(answer_with_fixture, stopped):
    with offline():
        result = answer_with_fixture("Nhân vật hay cộng đồng nào gắn với Hội An?", [], stopped=stopped)
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
    assert [s["entity_id"] for s in result["subjects"]] == ["dst:hoi-an"]
    assert "Hội An" in result["answer"]
    assert result["answer_scope_gaps"] == ["nhân vật hoặc cộng đồng cụ thể"]


@pytest.mark.parametrize("stopped", [True, False])
def test_regional_reference_for_single_culture_scope_preserves_destination_gap(answer_with_fixture, stopped):
    question = "Có nét văn hóa địa phương nào tại Quảng Ngãi để giới thiệu cho du khách?"
    province = claim("qa:province", "adm:51", "Tỉnh Quảng Ngãi", "topic:18", "CULTURE", "Nội dung cấp tỉnh.")
    local = claim("qa:local", "rec:447e8be38c9a259a1644", "Quảng Ngãi", "topic:18", "CULTURE", "Nội dung tại điểm.")
    with offline():
        result = answer_with_fixture(question, [province], stopped=stopped)
        exact = answer_with_fixture(question, [province, local], stopped=stopped)
        elsewhere = answer_with_fixture(question.replace("Quảng Ngãi", "Hội An"),
                                        [{**province, "entity_id": "adm:48", "entity": "Thành phố Đà Nẵng"}],
                                        stopped=stopped)
    if not stopped:
        # The published route is off outside the approved QA scope.
        for reply in (result, exact, elsewhere):
            assert not reply["knowledge_evidence"] and not reply.get("scope_resolution")
        return
    assert result["data_status"] == "REFERENCE"
    assert result["scope_resolution"]["candidate_entity_ids"] == [local["entity_id"], province["entity_id"]]
    assert result["cognition"]["complete"] is False
    gap, = result["cognition"]["coverage"]
    assert (gap["entity_id"], gap["topic_id"], gap["status"]) == (local["entity_id"], "topic:18", "MISSING")
    proof, = result["knowledge_evidence"]
    assert proof["status"] == "REFERENCE" and proof["background_only"] and proof["regional_context_only"]
    assert proof["entity_id"] == province["entity_id"] and proof["source_urls"] == province["sources"]
    assert "phạm vi Tỉnh Quảng Ngãi" in result["answer"]
    assert exact["data_status"] == "VERIFIED" and not exact.get("scope_resolution")
    assert [row["entity_id"] for row in exact["knowledge_evidence"]] == [local["entity_id"]]
    assert "Nội dung cấp tỉnh" not in elsewhere["answer"]


@pytest.mark.parametrize("stopped", [True, False])
def test_local_specialties_have_an_independent_scope(answer_with_fixture, stopped):
    question = "Những đặc sản nào của Hội An được nhiều người biết đến?"
    origin = claim("qa:origin", "dst:hoi-an", "Hội An", "topic:26/origin", "FOOD", "Mốc xuất xứ món mẫu.")
    specialty = claim("qa:specialty", "dst:hoi-an", "Hội An", "topic:26", "FOOD", "Đặc sản mẫu tại Hội An.")
    with offline():
        for rows in ([], [origin]):
            missing = answer_with_fixture(question, rows, stopped=stopped)
            assert missing["data_status"] == "UNKNOWN" and not missing["knowledge_evidence"]
            assert "Hội An" in missing["answer"] and "xuất xứ" not in missing["answer"]
            if stopped:
                gap, = missing["cognition"]["coverage"]
                assert (gap["entity_id"], gap["topic_id"], gap["status"]) == ("dst:hoi-an", "topic:26", "MISSING")
        exact = answer_with_fixture(question, [origin, specialty], stopped=stopped)
    if not stopped:
        assert not exact["knowledge_evidence"]
        return
    assert exact["data_status"] == "VERIFIED"
    proof, = exact["knowledge_evidence"]
    assert proof["claim_key"] == "topic:26" and proof["claim_ids"] == [specialty["knowledge_id"]]


@pytest.mark.parametrize("question", [
    "Văn hóa địa phương tại Quảng Ngãi năm 1900 thế nào?",
    "Văn hóa địa phương ở Quảng Ngãi, không lấy bối cảnh của toàn tỉnh?",
    "Văn hóa địa phương riêng tại điểm đến Quảng Ngãi?",
    "Văn hóa địa phương của người Chăm tại Quảng Ngãi?",
    "Vì sao văn hóa địa phương tại Quảng Ngãi đặc biệt?",
])
def test_limited_culture_queries_do_not_borrow_provincial_facts(answer_with_fixture, question):
    province = claim("qa:province", "adm:51", "Tỉnh Quảng Ngãi", "topic:18", "CULTURE", "Nội dung cấp tỉnh.")
    with offline():
        result = answer_with_fixture(question, [province], stopped=True)
    assert province["value"] not in result["answer"]
    assert not result.get("scope_resolution")
    assert not result["knowledge_evidence"]


def test_provincial_culture_requires_consistent_public_evidence(answer_with_fixture):
    question = "Giới thiệu một nét văn hóa địa phương tại Quảng Ngãi."
    province = claim("qa:province", "adm:51", "Tỉnh Quảng Ngãi", "topic:18", "CULTURE", "Nội dung cấp tỉnh.")
    other = {**province, "knowledge_id": "qa:other", "value": "Thông tin khác."}
    with offline():
        for rows in ([{**province, "sources": []}], [{**province, "status": "REVOKED"}], [province, other]):
            result = answer_with_fixture(question, rows, stopped=True)
            assert not result.get("scope_resolution") and not result["knowledge_evidence"]
            assert result["data_status"] == "UNKNOWN"


@pytest.mark.parametrize("question", [
    "Trừ đặc sản Hội An thì có gì?",
    "Đừng kể đặc sản Hội An.",
    "Ngoại trừ những đặc sản, ở Hội An còn gì hay?",
    "Đừng kể về nhân vật hay cộng đồng ở Hội An.",
    "Không cần nhân vật hay cộng đồng ở Hội An.",
])
def test_waived_topic_neither_retrieved_nor_reported_missing(answer_with_fixture, question):
    specialty = claim("qa:specialty", "dst:hoi-an", "Hội An", "topic:26", "FOOD", "Đặc sản mẫu tại Hội An.")
    with offline():
        for rows in ([], [specialty]):
            result = answer_with_fixture(question, rows, stopped=True)
            assert not result["knowledge_evidence"] and not result.get("answer_scope_gaps")
            assert not result.get("cognition", {}).get("coverage")
            assert "Hội An" in result["answer"]


def test_specialty_list_never_proves_absence_of_ingredient(answer_with_fixture):
    specialty = claim("qa:specialty", "dst:hoi-an", "Hội An", "topic:26", "FOOD", "Đặc sản mẫu tại Hội An.")
    with offline():
        for rows in ([], [specialty]):
            result = answer_with_fixture("Đặc sản của Hội An không có tôm?", rows, stopped=True)
            assert result["data_status"] in {"UNKNOWN", "PARTIAL"}
            assert any("nguyên liệu" in gap for gap in result["answer_scope_gaps"])
            assert "nơi chế biến" in result["answer"]


@pytest.mark.parametrize("question", [
    "Văn hóa địa phương ở Huế và Đà Nẵng?",
    "Văn hóa địa phương ở Huế, không hỏi Đà Nẵng.",
    "Văn hóa địa phương tại Hà Nội hay Huế?",
])
def test_multiple_places_do_not_borrow_provincial_context(answer_with_fixture, question):
    province = claim("qa:province", "adm:46", "Thành phố Huế", "topic:18", "CULTURE", "Nội dung cấp tỉnh.")
    with offline():
        result = answer_with_fixture(question, [province], stopped=True)
    assert not result["knowledge_evidence"] and province["value"] not in result["answer"]
