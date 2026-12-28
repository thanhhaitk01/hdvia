"""Exercise all combinations in fake, offline data. No evaluation or extra rights."""
import pytest

from knowledge_recognition import recognize
from selfqa_catalog import catalog
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


QUESTIONS = [q for q in catalog() if "cơ sở thờ tự và nghi lễ" in q]
FIELDS = {
    "topic:20": "Tại địa bàn mô phỏng, cộng đồng thực hành tín ngưỡng thờ tổ nghề truyền thống.",
    "topic:21": "Ở địa bàn mô phỏng, cơ sở thờ tự là ngôi miếu mẫu của cộng đồng.",
    "topic:20/ritual_practice": "Trong nghi lễ minh họa, người tham gia thực hiện nghi thức dâng hương tại ngôi miếu mẫu.",
}


@pytest.mark.parametrize("question", QUESTIONS)
@pytest.mark.parametrize("mode", ["ordered", "reversed", "foreign", "withdrawn"])
def test_only_separately_supported_fields_are_visible(question, mode, answer_frozen):
    assert len(QUESTIONS) == 8
    entity, = recognize(question)["entities"]
    for mask in range(8):
        expected = set()
        supplied = []
        for i, (field, sentence) in enumerate(FIELDS.items()):
            row = claim(f"mock-{i}", entity["entity_id"], entity["name"], field, "RELIGION", sentence)
            if (1 << i) & mask:
                expected.add(field)
            elif mode == "foreign":
                row.update(entity_id="dst:qa-other", entity="Địa bàn mô phỏng khác")
            elif mode == "withdrawn":
                row.update(status="REVOKED", publication_authorized=False)
            else:
                continue
            supplied.append(row)
        if mode == "reversed":
            supplied.reverse()
        with offline():
            result = answer_frozen(question, supplied)
        assert result["data_status"] == ("VERIFIED" if mask == 7 else "PARTIAL" if mask else "UNKNOWN")
        rows = result.get("knowledge_evidence", [])
        assert {(r["entity_id"], r["claim_key"]) for r in rows} == {
            (entity["entity_id"], field) for field in expected}
        for field, text in FIELDS.items():
            assert (text in result["answer"]) == (field in expected)
