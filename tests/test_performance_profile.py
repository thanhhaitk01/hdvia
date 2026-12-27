"""Different dimensions of a named practice must not borrow each other's sources."""
import pytest

from answer_recovery import performance_target
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


def _row(key, text, **changes):
    entity, = recognize("Phú Thọ")["entities"]
    return claim("qa:" + key, entity["entity_id"], entity["name"], "topic:22", "CULTURE",
                 text, "https://example.invalid/" + key) | changes


_FIRST = ("Năm 2001, UNESCO ghi danh Hát Mẫu Phú Thọ vào danh sách di sản văn hóa phi vật thể "
          "cần bảo vệ khẩn cấp.")
_SECOND = "Năm 2019, UNESCO chuyển di sản này sang danh sách đại diện của nhân loại."
_TIMELINE = _FIRST + " " + _SECOND
_YEARS = "Vì sao có hai mốc 2001 và 2019 khi nói về Hát Mẫu Phú Thọ?"
_BELIEF = "Hát Mẫu Phú Thọ gắn với tín ngưỡng nào?"
_FORM = "Hát Mẫu Phú Thọ là gì?"


def _records():
    return {
        "form": _row("form", "Hát Mẫu là một hình thức diễn xướng dân gian của Phú Thọ."),
        "belief": _row("belief", "Hát Mẫu ở Phú Thọ gắn với tín ngưỡng thờ tổ nghề."),
        "years": _row("years", _TIMELINE),
        "ritual": _row("ritual", "Hát Mẫu Phú Thọ gắn với nghi thức Mẫu."),
        "venue": _row("venue", "Hát Mẫu được diễn xướng tại đình Mẫu."),
    }


@pytest.mark.parametrize("question,selected", [
    (_FORM, "form"), ("Hát Mẫu ở Phú Thọ là loại hình nghệ thuật gì?", "form"),
    (_BELIEF, "belief"), ("Tín ngưỡng nào gắn với Hát Mẫu tại Phú Thọ?", "belief"),
    (_YEARS, "years"), ("Hai mốc năm 2001 và 2019 có ý nghĩa gì đối với Hát Mẫu Phú Thọ?", "years"),
    ("Hát Mẫu Phú Thọ gắn với nghi thức nào?", "ritual"),
    ("Hát Mẫu Phú Thọ thường được diễn xướng ở đâu?", "venue"),
])
def test_one_dimension_keeps_only_its_own_evidence(answer_frozen, question, selected):
    records = _records()
    expected = records[selected]
    with offline():
        for rows in (list(records.values()), list(reversed(records.values()))):
            result = answer_frozen(question, rows)
            assert result["data_status"] == "VERIFIED" and result["answer"] == expected["value"]
            evidence, = result["knowledge_evidence"]
            assert evidence["claim_revisions"] == [{"knowledge_id": expected["knowledge_id"], "revision": 2}]
            assert evidence["source_urls"] == result["sources"] == expected["sources"]
            assert evidence["fact"] == expected["value"]


@pytest.mark.parametrize("changes", [
    {"publication_authorized": False}, {"publication_status": "NOT_PUBLISHED"},
    {"status": "REVOKED"}, {"status": "PENDING_REVIEW"}, {"entity_id": "dst:hue"},
    {"topic_id": "topic:18"}, {"domain": "FESTIVAL"}, {"event_year": 2023},
    {"sources": []}, {"related_entity_id": "adm:31"},
    {"value": "Hát Mẫu là một hình thức diễn xướng. Hát Mẫu là một loại hình ca hát."},
    {"value": "Hát Mẫu không là một loại hình nghệ thuật."},
    {"value": "Hát Khác là một hình thức diễn xướng, khác Hát Mẫu."},
    {"value": "Hát Mẫu là một loại hình nghệ thuật. Thông tin này chưa xác nhận."},
])
def test_no_reuse_of_irrelevant_or_unapproved_profiles(answer_frozen, changes):
    records = _records()
    records["form"].update(changes)
    with offline():
        result = answer_frozen(_FORM, list(records.values()))
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


@pytest.mark.parametrize("rows", [
    [_row("first", _FIRST), _row("second", _SECOND)],
    [_row("wrong-early", _TIMELINE.replace("2001", "2002"))],
    [_row("wrong-late", _TIMELINE.replace("2019", "2018"))],
    [_row("different", _TIMELINE.replace("Hát Mẫu", "Hát Khác"))],
    [_row("uncertain", _TIMELINE.replace("chuyển", "dự kiến chuyển"))],
    [_row("mixed", _FIRST + " Một loại hình khác được nhắc đến. " + _SECOND)],
    [_row("single", _FIRST)], [_row("reversed", _SECOND + " " + _FIRST)],
])
def test_transfer_requires_both_events_in_one_reviewed_revision(answer_frozen, rows):
    with offline():
        result = answer_frozen(_YEARS, rows)
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


def test_conflicting_beliefs_do_not_collapse_to_one_source(answer_frozen):
    other = _row("other", "Hát Mẫu gắn với tín ngưỡng thờ Mẫu.")
    with offline():
        for rows in ([other, _records()["belief"]], [_records()["belief"], other]):
            result = answer_frozen(_BELIEF, rows)
            assert result["data_status"] == "UNKNOWN" and not result["sources"]


@pytest.mark.parametrize("question", [
    "Hát Mẫu Phú Thọ là gì và giá vé hôm nay bao nhiêu?",
    "Vì sao có hai mốc 2019 và 2001 khi nói về Hát Mẫu Phú Thọ?",
    "Hát Mẫu Phú Thọ và Hát Khác là gì?",
    "Hát Mẫu gắn với tín ngưỡng nào?",
    "Hát Mẫu Phú Thọ gắn với tín ngưỡng nào và có từ năm nào?",
])
def test_no_single_dimension_inference_for_other_questions(question):
    assert performance_target(question, "Phú Thọ") is None
