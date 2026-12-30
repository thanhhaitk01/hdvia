"""A guide's question about a landmark is narrower than a city's tourism profile."""
import pytest

from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


def example(site="Chùa Cầu", place="Hội An"):
    city, = recognize(place)["entities"]
    question = f"Khi tham quan {site} ở {place}, du khách có thể quan sát hoa văn nào?"
    row = claim("qa:detail", city["entity_id"], place, "topic:40", "TOURISM",
                f"Ở {site} tại {place}, du khách có thể quan sát hoa văn mẫu.")
    return question, {**row, "question": question, "claim_subject": site}


@pytest.mark.parametrize("site,place", [
    ("Chùa Cầu", "Hội An"), ("Cầu Rồng", "Đà Nẵng"),
    ("Văn Miếu – Quốc Tử Giám", "Hà Nội"), ("Cầu ngói Thanh Toàn", "Huế"),
])
def test_only_same_subject_and_detail_with_reviewed_city(answer_frozen, site, place):
    question, row = example(site, place)
    with offline():
        result = answer_frozen(question, [row])
    assert result["data_status"] == "VERIFIED"
    assert result["answer"] == row["value"] and result["sources"] == row["sources"]
    assert result["knowledge_evidence"][0]["claim_ids"] == ["qa:detail"]


@pytest.mark.parametrize("edit", [
    {"entity_id": "dst:hue"}, {"claim_subject": "Cầu khác"}, {"status": "REVOKED"},
    {"publication_authorized": False}, {"question": "Có thể tham quan gì tại Hội An?"},
    {"review_only": True}, {"value": "Hội An là một điểm đến."},
    {"value": "Chùa Cầu tại Hội An chưa có tư liệu."}, {"topic_id": "topic:27"},
    {"related_entity_id": "dst:ha-noi"}, {"event_year": 2022}, {"sources": []},
])
def test_site_detail_not_a_city_guess(answer_frozen, edit):
    question, row = example()
    with offline():
        result = answer_frozen(question, [{**row, **edit}])
    assert result["data_status"] == "UNKNOWN" and not result.get("knowledge_evidence")


def test_site_detail_keeps_conflicts_and_wrong_qualifiers_out(answer_frozen):
    question, row = example()
    wrong, bad = example("Chùa Cầu", "Huế")
    with offline():
        conflict = {**row, "knowledge_id": "qa:other", "value": row["value"].replace("mẫu", "khác")}
        for prompt, rows in [(question, [row, conflict]), (wrong, [bad])]:
            result = answer_frozen(prompt, rows)
            assert result["data_status"] != "VERIFIED"
            assert not result.get("knowledge_evidence")


@pytest.mark.parametrize("variant", ["copy", "plain-copy", "other-detail"])
def test_verb_only_or_question_is_not_a_supported_observation(answer_frozen, variant):
    question, row = example()
    value = {"copy": question, "plain-copy": question[:-1],
             "other-detail": row["value"].replace("hoa văn", "mái ngói")}[variant]
    with offline():
        assert answer_frozen(question, [dict(row, value=value)])["data_status"] == "UNKNOWN"
