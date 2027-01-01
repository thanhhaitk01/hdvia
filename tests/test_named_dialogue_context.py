"""Bound local references and re-read facts under the active subject."""
import pytest

from answer_requirements import requested_details, unsupported_details
from chat_context import contextualize, issue_context, read_context
from guide_vietnam import compound_site
from tests.test_conversation_issue59 import chat
from tests.test_reviewed_life_dates import FACT, evidence


@pytest.mark.parametrize("question, name", [
    ("Chùa Cầu ở Hội An có gì đặc biệt, tại sao nó được xây dựng?", "Chùa Cầu"),
    ("Cầu Rồng tại Đà Nẵng có gì nổi bật và vì sao nó được xây dựng?", "Cầu Rồng"),
])
def test_in_turn_site_reference_is_bounded_and_only_editorial(chat, question, name):
    _, user = chat
    _, post = user("site-purpose")
    prior = post("Giới thiệu Thanh Hóa")
    for token in ("", prior["context_token"]):
        response = post(question, token)
        assert name in response["answer"] and "chưa có đủ căn cứ" in response["answer"]
        assert "Thanh Hóa" not in response["answer"]
        assert response["result"]["data_status"] == "REFERENCE"
        assert not response["result"]["knowledge_evidence"]


@pytest.mark.parametrize("label", [
    "Chùa Cầu ở Hà Nội", "Một cây cầu", "Chùa Cầu và Cầu Rồng",
    "Thác Bản Giốc", "Giá vé Chùa Cầu", "Chùa Cầu hôm nay",
])
def test_unresolved_or_out_of_scope_reference_stays_unresolved(label):
    question = f"{label} có gì đặc biệt, vì sao nó được xây dựng?"
    assert compound_site(question) is None
    assert contextualize(question, {})[2]


def test_natural_facet_never_overwrites_explicit_or_ambiguous_subject():
    ctx = {"subjects": ["Hội An"]}
    for prompt in ("Cho tôi biết thêm về ẩm thực.", "Cho mình hỏi về lịch sử?",
                   "Ke cho toi them ve am thuc", "Cho toi biet them ve van hoa"):
        assert contextualize(prompt, ctx)[0].endswith("Hội An")
        assert contextualize(prompt, ctx, True) == (prompt, False, "")
        assert contextualize(prompt, {"subjects": ["Huế", "Hội An"]})[2]
    for prompt in ("Cho tôi biết thêm về ẩm thực Huế.", "Cho tôi biết thêm về ẩm thực ở Địa Danh Mới."):
        assert contextualize(prompt, ctx) == (prompt, False, "")


def test_signed_person_and_bounded_date_followup():
    question = "Vua Gia Long là ai, ông ấy sinh năm nào?"
    assert contextualize(question, {}) == (question, False, "")
    assert contextualize("Người lạ là ai, ông ấy sinh năm nào?", {})[2]
    assert contextualize("Vua Gia Long và Nguyễn Du là ai, ông ấy sinh năm nào?", {})[2]
    person = {"name": "Gia Long", "entity_id": "person:gia-long", "entity_type": "PERSON"}
    token = issue_context("secret", 1, 2, {"subjects": [person], "intent": "PEOPLE"})
    prompt = "Ông mất năm nào?"
    assert contextualize(prompt, read_context("secret", token, 1, 2)) == ("Gia Long mất năm nào?", False, "")
    assert contextualize(prompt, read_context("secret", token, 2, 2))[0] == prompt
    assert contextualize(prompt, {"subjects": ["Hội An"]})[2]
    assert contextualize("Ông Nguyễn Du mất năm nào?", {"subjects": ["Gia Long"]})[0] == "Ông Nguyễn Du mất năm nào?"


@pytest.mark.parametrize("q", [
    "Trần Minh Anh mất năm nào?", "Trần Minh Anh sinh khi nào?",
    "Trần Minh Anh là ai, bà ấy sinh năm nào?",
])
def test_single_year_can_use_a_complete_reviewed_lifespan(q):
    def gaps(prompt, *rows):
        return unsupported_details(requested_details(prompt), rows, question=prompt)

    assert not gaps(q, evidence())
    assert gaps(q.replace("Anh", "Ánh"), evidence())
    assert gaps(q, evidence(publication_authorized=False))
    assert gaps(q, evidence(), evidence(FACT.replace("1980", "1981")))
    assert gaps(q, evidence(FACT.replace("1904", "1900")))
    assert gaps("Vua " + q, evidence())
    assert not gaps("Vua " + q, evidence("Vua " + FACT))


def test_weather_alternative_keeps_day_selection_scoped():
    ctx = {"journey_id": 5, "subjects": ["Huế", "Hội An"]}
    prompt = "Nếu trời đổ mưa thì nên đi đâu thay thế?"
    assert "ngày nào" in contextualize(prompt, ctx)[2]
    assert contextualize(prompt, {}) == (prompt, False, "")
    assert contextualize("Nếu ngày 2 mưa thì nên đi đâu thay thế?", ctx)[1]
