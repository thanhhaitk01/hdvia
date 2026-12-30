"""Scoped edition requests. All report data below are synthetic."""
from datetime import date

import pytest

from festival_outcomes import edition_detail, ritual_title_only
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


Q = "Lễ hội Đèn Mẫu năm 2024 ở Huế khai mạc khi nào, ở đâu và có chủ đề gì?"
RITUAL = "Lễ Khao lề thế lính Hoàng Sa năm 2024 tại Lý Sơn, Quảng Ngãi được tổ chức ở đình nào và tưởng nhớ ai?"


def report(question=Q, name="Đèn Mẫu", place="Huế", value=None):
    entity = recognize(place)["entities"][0]
    text = value or "Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề Ánh Đèn."
    item = claim("fixture:opening", entity["entity_id"], place, "topic:19", "FESTIVAL_OUTCOME", text)
    item["question"] = question
    item["festival_outcome"] = {
        "name": name, "festival_id": "fixture:festival", "year": 2024, "one_edition_per_year": True,
        "edition_start": "2024-04-08", "edition_end": "2024-04-10", "activity_date": "2024-04-08",
        "activity": "OTHER", "report_date": "2024-04-09", "outcome": "OCCURRED",
        "evidence_kind": "POST_EVENT_REPORT",
    }
    return item


def test_opening_needs_its_own_approved_source_and_no_conflict(answer_frozen):
    item = report()
    conflict = report(value=item["value"].replace("Ánh Đèn", "Ngọn Lửa")) | {"knowledge_id": "fixture:two"}
    with offline():
        result = answer_frozen(Q, [item])
        assert result["intent"] == "CURRENT_EVENTS" and result["data_status"] == "VERIFIED"
        assert result["answer"] == item["value"] and result["sources"] == item["sources"]
        assert result["knowledge_evidence"][0]["claim_revisions"] == [
            {"knowledge_id": item["knowledge_id"], "revision": item["revision"]}]
        for rows in ([item, conflict], [conflict, item]):
            assert not answer_frozen(Q, rows)["knowledge_evidence"]


@pytest.mark.parametrize("change", [
    {"publication_authorized": False}, {"review_only": True}, {"status": "REVOKED"}, {"sources": []},
    {"domain": "FESTIVAL"}, {"event_year": 2023}, {"entity": "Hà Nội"}, {"entity_id": "dst:ha-noi"},
    {"question": Q.replace(" và có chủ đề gì", "")}, {"value": "Lễ hội Đèn Mẫu ở Huế chưa khai mạc."},
    {"value": "Ngày 8/4/2024, lễ hội Đèn Mẫu dự kiến khai mạc tại Huế với chủ đề Ánh Đèn."},
    {"value": "Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế."},
    {"value": "Ngày 7/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề Ánh Đèn."},
])
def test_opening_withholds_unsuitable_claims(answer_frozen, change):
    with offline():
        outcome = answer_frozen(Q, [report() | change])
        assert outcome["data_status"] == "UNKNOWN" and not outcome["knowledge_evidence"]


@pytest.mark.parametrize("change", [
    {"name": "Hoa Mẫu"}, {"year": 2023}, {"one_edition_per_year": False},
    {"report_date": "2024-04-07"}, {"report_date": "2099-04-09"}, {"activity_date": "2024-04-09"},
    {"evidence_kind": "ANNOUNCED_PROGRAMME"}, {"activity": "BOAT_RACE"}, {"outcome": "CANCELED"},
])
def test_opening_checks_reporting_and_activity_metadata(answer_frozen, change):
    item = report()
    item["festival_outcome"].update(change)
    with offline():
        assert not answer_frozen(Q, [item])["knowledge_evidence"]


@pytest.mark.parametrize(("question", "name", "place", "text"), [
    ("Lễ hội Mẫu Ngũ Hành Sơn năm 2024 ở Đà Nẵng khai mạc khi nào, ở đâu?", "Mẫu Ngũ Hành Sơn",
     "Đà Nẵng", "Ngày 8/4/2024, lễ hội Mẫu Ngũ Hành Sơn khai mạc tại Sân Mẫu ở Đà Nẵng."),
    ("Lễ hội Trồng Rau ở Hội An ngày 8/4/2024 diễn ra tại làng nào và có ý nghĩa gì?", "Trồng Rau",
     "Hội An", "Ngày 8/4/2024, lễ hội Trồng Rau tại làng Mẫu ở Hội An nhằm cầu mùa."),
    ("Lễ hội Mùa Thu năm 2024 tại Hà Nội được tổ chức ở đâu và kỷ niệm sự kiện nào?", "Mùa Thu",
     "Hà Nội", "Ngày 8/4/2024, lễ hội Mùa Thu tại Hà Nội kỷ niệm sự kiện Mẫu."),
    ("Lễ hội Đèn Hạ Long 2024 khai mạc khi nào, ở đâu và có chủ đề gì?", "Đèn Hạ Long",
     "Hạ Long", "Ngày 8/4/2024, lễ hội Đèn Hạ Long khai mạc tại Sân Mẫu với chủ đề Ánh Đèn."),
    ("Festival Đèn Đà Lạt lần thứ V năm 2024 khai mạc khi nào và ở quảng trường nào?", "Đèn Đà Lạt lần thứ V",
     "Đà Lạt", "Festival Đèn Đà Lạt lần thứ V khai mạc ngày 8/4/2024 ở Quảng trường Mẫu."),
    (RITUAL.replace("Khao lề thế lính Hoàng Sa", "Tri Ân Mẫu"), "Tri Ân Mẫu", "Lý Sơn",
     "Ngày 8/4/2024, ở Lý Sơn, Quảng Ngãi có lễ Tri Ân Mẫu tại đình Mẫu để tưởng nhớ nhóm Mẫu."),
])
def test_past_edition_routes_only_its_own_question(answer_frozen, question, name, place, text):
    with offline():
        rejected = answer_frozen(question, [])
        assert rejected["intent"] == "CURRENT_EVENTS" and rejected["data_status"] == "UNKNOWN"
        row = report(question, name, place, text)
        outcome = answer_frozen(question, [row])
        assert outcome["data_status"] == "VERIFIED" and outcome["answer"] == text
        assert not answer_frozen(question, [row | {"entity_id": "adm:51"}])["knowledge_evidence"]


@pytest.mark.parametrize("question", [
    "Hoàng Sa thuộc nước nào?", "Ai có chủ quyền đối với quần đảo Hoàng Sa?",
    "Lễ Khao lề thế lính Hoàng Sa nói lên điều gì về chủ quyền?",
    RITUAL.replace("ai?", "ai và Hoàng Sa thuộc nước nào?"), RITUAL.replace("Lý Sơn", "Trường Sa"),
    RITUAL.replace("Lý Sơn", "quần đảo Hoàng Sa"), RITUAL + " Ai sở hữu Paracel Islands?",
])
def test_archipelago_and_mixed_questions_keep_sovereignty_scope(answer_frozen, question):
    with offline():
        result = answer_frozen(question, [])
        assert result["intent"] == "SOVEREIGNTY" and not result["knowledge_evidence"]


def test_closed_period_only():
    today = date(2025, 3, 1)
    for phrasing in ("năm 2025", "năm 2027", "dự kiến năm 2024", "ngày 31/2/2024", "ngày 1/3/2025"):
        assert edition_detail(Q.replace("năm 2024", phrasing), today=today) is None
    assert ritual_title_only(RITUAL, today=today)


def test_ritual_title_in_a_venue_request_does_not_answer_a_different_question(answer_frozen):
    with offline():
        result = answer_frozen(RITUAL, [])
        assert result["intent"] == "CURRENT_EVENTS"
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


def test_conflicting_cancellation_cannot_be_dropped_as_an_incomplete_opening(answer_frozen):
    opened = report()
    canceled = report(value="Lễ hội Đèn Mẫu đã hủy.") | {"knowledge_id": "fixture:canceled"}
    canceled["festival_outcome"]["outcome"] = "CANCELED"
    with offline():
        for rows in ([opened, canceled], [canceled, opened]):
            assert not answer_frozen(Q, rows)["knowledge_evidence"]


@pytest.mark.parametrize("suffix", ["?", "？", "."])
def test_question_is_not_a_post_event_fact(answer_frozen, suffix):
    row = report(value="Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề gì" + suffix)
    with offline():
        assert answer_frozen(Q, [row])["data_status"] == "UNKNOWN"


@pytest.mark.parametrize("plan", ["chỉ dự tính", "dự trù", "dự kiến", "sắp", "có thể", "đề xuất"])
def test_planned_opening_is_not_proof_of_occurrence(answer_frozen, plan):
    row = report(value=f"Ngày 8/4/2024, lễ hội Đèn Mẫu {plan} khai mạc tại Huế với chủ đề Ánh Đèn.")
    with offline():
        answer = answer_frozen(Q, [row])
        assert answer["data_status"] == "UNKNOWN" and not answer["knowledge_evidence"]


@pytest.mark.parametrize("suffix", [".", ":", " là.", " “”.", ": …", " nào.", " đang cập nhật."])
def test_theme_label_without_a_theme_cannot_answer_the_question(answer_frozen, suffix):
    row = report(value="Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề" + suffix)
    with offline():
        answer = answer_frozen(Q, [row])
        assert answer["data_status"] == "UNKNOWN" and not answer["knowledge_evidence"]


@pytest.mark.parametrize("theme", [" Ánh Đèn", " là “Ánh Đèn”", ": “Ánh Đèn”", " “Bừng sáng cùng Kỳ quan”"])
def test_reported_theme_is_preserved_verbatim(answer_frozen, theme):
    row = report(value=f"Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề{theme}.")
    with offline():
        answer = answer_frozen(Q, [row])
        assert answer["data_status"] == "VERIFIED" and answer["answer"] == row["value"]
        assert answer["sources"] == row["sources"]


@pytest.mark.parametrize("statement", [
    pytest.param("khai mạc tại Huế với chủ đề đang được cập nhật.", id="VH01"),
    pytest.param("khai mạc tại Huế với chủ đề đang chờ xác nhận.", id="VH02"),
    pytest.param("khai mạc tại Huế với chủ đề: TBA.", id="VH03"),
    pytest.param("có khả năng khai mạc tại Huế với chủ đề Ánh Đèn.", id="VH04"),
    "khai mạc tại Huế với chủ đề: TBD.",
    "khai mạc tại Huế với chủ đề: T.B.A.",
    "khai mạc tại Huế với chủ đề “TBC”.",
    "khai mạc tại Huế với chủ đề: Đang được cập nhật.",
    "khai mạc tại Huế với chủ đề: Chờ công bố.",
    "khai mạc tại Huế với chủ đề “Ánh Đèn.",
    "khai mạc tại Huế với chủ đề Ánh Đèn chưa được xác nhận.",
    "khai mạc tại Huế với chủ đề “Ánh Đèn” chưa được xác nhận.",
    "có lẽ khai mạc tại Huế với chủ đề Ánh Đèn.",
    "đang chuẩn bị khai mạc tại Huế với chủ đề Ánh Đèn.",
    "có khả năng đã khai mạc tại Huế với chủ đề Ánh Đèn.",
    "tổ chức họp báo về lễ khai mạc tại Huế với chủ đề Ánh Đèn.",
])
def test_occurred_metadata_cannot_replace_an_opening_or_a_named_theme(answer_frozen, statement):
    row = report(value="Ngày 8/4/2024, lễ hội Đèn Mẫu " + statement)
    with offline():
        answer = answer_frozen(Q, [row])
        assert answer["data_status"] == "UNKNOWN" and not answer["knowledge_evidence"]


@pytest.mark.parametrize("theme", [
    "“Không gian ánh sáng”", "“Sẽ lại về”", "“Đang chờ bình minh”",
    "“Dự kiến cho tương lai”", "«TBA – Tình bạn Á Đông»",
])
def test_words_inside_a_quoted_title_do_not_qualify_the_opening(answer_frozen, theme):
    row = report(value=f"Ngày 8/4/2024, lễ hội Đèn Mẫu đã chính thức khai mạc tại Huế với chủ đề {theme}.")
    with offline():
        answer = answer_frozen(Q, [row])
        assert answer["data_status"] == "VERIFIED" and answer["answer"] == row["value"]
        assert answer["sources"] == row["sources"]


@pytest.mark.parametrize("notice", [
    pytest.param("Đang trong quá trình cập nhật", id="VH05"),
    pytest.param("Chưa có thông tin", id="VH06"),
    pytest.param("Chưa có tên chính thức", id="VH07"),
    "Hiện chưa có thông tin chính thức", "Tên chủ đề đang được xác nhận",
    "Đang trong quá trình chờ phê duyệt", "Chưa có chủ đề", "Chưa được công bố",
])
def test_quotation_marks_do_not_make_a_pending_notice_a_theme(answer_frozen, notice):
    row = report(value=f"Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề “{notice}”.")
    with offline():
        result = answer_frozen(Q, [row])
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


@pytest.mark.parametrize("statement", [
    pytest.param("Thông tin lễ hội Đèn Mẫu khai mạc tại Huế ngày 8/4/2024 với chủ đề “Ánh Đèn” "
                 "đã bị bác bỏ.", id="VH08"),
    "Ban tổ chức phủ nhận tin lễ hội Đèn Mẫu khai mạc tại Huế ngày 8/4/2024 với chủ đề “Ánh Đèn”.",
    "Có tin đồn ngày 8/4/2024, tại Huế đã diễn ra lễ khai mạc lễ hội Đèn Mẫu với chủ đề “Ánh Đèn”.",
    "Nếu thời tiết thuận lợi, lễ hội Đèn Mẫu khai mạc tại Huế ngày 8/4/2024 với chủ đề “Ánh Đèn”.",
    "Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề “Ánh Đèn” nếu đủ điều kiện.",
    "Ngày 8/4/2024, tại Huế đã diễn ra họp báo về lễ khai mạc lễ hội Đèn Mẫu với chủ đề “Ánh Đèn”.",
    "Ngày 8/4/2024, tại Huế đã diễn ra lễ khai mạc lễ hội khác, có đoàn Đèn Mẫu với chủ đề “Ánh Đèn”.",
])
def test_opening_must_be_asserted_not_denied_or_conditional(answer_frozen, statement):
    with offline():
        result = answer_frozen(Q, [report(value=statement)])
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


@pytest.mark.parametrize("statement", [
    pytest.param("Ngày 8/4/2024, tại Huế đã diễn ra lễ khai mạc lễ hội Đèn Mẫu với chủ đề “Ánh Đèn”.",
                 id="VH09"),
    "Ngày 8/4/2024, tại Huế diễn ra lễ khai mạc của lễ hội Đèn Mẫu với chủ đề “Nếu mùa xuân về”.",
    "Lễ khai mạc lễ hội Đèn Mẫu đã diễn ra tại Huế ngày 8/4/2024 với chủ đề “Tin đồn mùa hạ”.",
])
def test_opening_ceremony_keeps_the_exact_report_and_sources(answer_frozen, statement):
    row = report(value=statement)
    with offline():
        result = answer_frozen(Q, [row])
        assert result["data_status"] == "VERIFIED" and result["answer"] == statement
        assert result["sources"] == row["sources"] == result["knowledge_evidence"][0]["source_urls"]


OPENED = "Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề “Ánh Đèn”."


@pytest.mark.parametrize("statement, accepted", [
    pytest.param(OPENED, True, id="LX01"),
    pytest.param("Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Đà Nẵng. Đoàn Huế tham dự với chủ đề “Ánh Đèn”.",
                 False, id="LX02"),
    pytest.param("Ngày 8/4/2024, lễ hội Đèn Mẫu khai mạc tại Huế. Triển lãm ảnh bên lề có chủ đề “Ánh Đèn”.",
                 False, id="LX03"),
    pytest.param(OPENED + " Ban tổ chức bác bỏ tin đồn về giá vé.", True, id="LX04"),
    pytest.param(OPENED + " Ban tổ chức bác bỏ thông tin lễ hội bị hủy.", True, id="LX05"),
    pytest.param(OPENED + " Thông tin về lễ khai mạc này đã bị bác bỏ.", False, id="LX06"),
    pytest.param(OPENED.replace("Huế", "Đà Nẵng") + " Đoàn Huế tham dự.", False, id="LX07"),
    pytest.param("Ngày 8/4/2024, đoàn Huế đến dự họp báo. Lễ hội Đèn Mẫu khai mạc tại Đà Nẵng "
                 "với chủ đề “Ánh Đèn”.", False, id="LX08"),
    pytest.param(OPENED + " Triển lãm ảnh bên lề có tên “Sắc màu”.", True, id="LX09"),
    pytest.param(OPENED + " Đoàn Đà Nẵng tham dự.", True, id="LX10"),
    ("Ngày 8/4/2024, đoàn Huế tham dự họp báo. Lễ hội Đèn Mẫu khai mạc tại Huế với chủ đề “Ánh Đèn”.", False),
    (OPENED.replace("tại Huế", "tại Đà Nẵng, đoàn Huế tham dự"), False),
    (OPENED.replace("với chủ đề", "và triển lãm bên lề có chủ đề"), False),
    (OPENED + " Ban tổ chức bác bỏ thông tin trên.", False),
])
def test_opening_details_must_belong_to_one_assertion(answer_frozen, statement, accepted):
    row = report(value=statement)
    with offline():
        answer = answer_frozen(Q, [row])
        if accepted:
            assert answer["data_status"] == "VERIFIED" and answer["answer"] == statement
            assert answer["sources"] == row["sources"]
        else:
            assert answer["data_status"] == "UNKNOWN" and not answer["knowledge_evidence"]


@pytest.mark.parametrize("statement, accepted", [
    pytest.param(OPENED + " Ban tổ chức sau đó xác nhận chủ đề chính thức là “Sắc Xuân”.", False, id="DC01"),
    pytest.param(OPENED + " Ban tổ chức xác nhận chủ đề “Ánh Đèn” chỉ dành cho triển lãm bên lề.",
                 False, id="DC02"),
    pytest.param(OPENED + " Thông báo về chủ đề “Ánh Đèn” đã được rút lại.", False, id="DC03"),
    pytest.param(OPENED + " Lễ bế mạc diễn ra tại Đà Nẵng.", True, id="DC04"),
    pytest.param(OPENED.replace("Ngày", "Tối"), True, id="DC05"),
    pytest.param(OPENED.replace("Ngày", "Tối ngày"), True, id="DC06"),
    pytest.param(OPENED.replace("Ngày", "Vào ngày"), True, id="DC07"),
    pytest.param(OPENED.replace("tại Huế", "tại Quảng trường Mẫu, thành phố Huế"), True, id="DC08"),
    pytest.param(OPENED.replace("Huế", "Huế, với sự tham dự của đoàn Đà Nẵng,"), True, id="DC09"),
    pytest.param(OPENED + " Ban tổ chức xác nhận lại chủ đề chính thức là “Ánh Đèn”.", True, id="DC10"),
    (OPENED.replace("Ngày", "Vào buổi tối ngày"), True),
    (OPENED.replace("Ngày", "Vào sáng ngày"), True),
    (OPENED + " Ban tổ chức xác nhận chủ đề chính thức là “Ánh Đèn Mới”.", False),
    (OPENED + " “Ánh Đèn” chỉ dành cho triển lãm.", False),
    (OPENED + " Ban tổ chức đã đổi địa điểm sang Đà Nẵng.", False),
    (OPENED.replace("Huế", "Đà Nẵng, với sự tham dự của đoàn Huế,"), False),
    (OPENED + " Ban tổ chức xác nhận lại chủ đề chính thức là “Ánh Đèn”, sau đó rút lại.", False),
    (OPENED.replace("“Ánh Đèn”", "Ánh Đèn") + " Ban tổ chức đã xác nhận chủ đề chính thức là Ánh Đèn.", True),
])
def test_opening_qualifiers_and_theme_reconfirmation(answer_frozen, statement, accepted):
    item = report(value=statement)
    with offline():
        response = answer_frozen(Q, [item])
    if accepted:
        assert response["data_status"] == "VERIFIED"
        assert response["answer"] == statement and response["sources"] == item["sources"]
    else:
        assert response["data_status"] == "UNKNOWN"
        assert not response["knowledge_evidence"] and statement not in response["answer"]


def test_same_edition_cancellation_must_not_depend_on_question_spelling(answer_frozen):
    canceled = report(question="Lễ hội Đèn Mẫu năm 2024 tại Huế có diễn ra không?",
                      value="Lễ hội Đèn Mẫu bị hủy.") | {"knowledge_id": "fixture:canceled"}
    canceled["festival_outcome"]["outcome"] = "CANCELED"
    with offline():
        for rows in ([report(), canceled], [canceled, report()]):
            assert answer_frozen(Q, rows)["data_status"] == "UNKNOWN"
        canceled["status"] = "REVOKED"
        assert answer_frozen(Q, [report(), canceled])["data_status"] == "VERIFIED"
