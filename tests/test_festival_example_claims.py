"""Synthetic, offline checks for a local example versus an edition notice."""
from datetime import date

import pytest

from festival_outcomes import cultural_festival_profile, festival_example_supported, festival_outcome
from test_reviewed_answer_scopes import claim


PLACE = {"entity_id": "dst:hue", "name": "Huế"}


def _profile(key, value, *, slot=None):
    row = claim("mock:" + key, PLACE["entity_id"], PLACE["name"], "topic:19",
                "FESTIVAL", value, f"https://example.invalid/{key}")
    return dict(row, festival_evidence_kind="CULTURAL_PROFILE", claim_slot=slot or key)


@pytest.mark.parametrize("value", [
    "Lễ hội Mẫu tại Huế đã bị hủy.",
    "Ban tổ chức thông báo huỷ lễ hội Mẫu tại Huế.",
    "Lễ hội Mẫu tại Huế tạm hoãn.",
    "Thông báo ngừng tổ chức lễ hội Mẫu tại Huế.",
    "Lễ hội Mẫu ở Huế đã dừng tổ chức.",
    "Ngày 22/12/2031, lễ hội Mẫu diễn ra ở Huế.",
    "Ngày 22-12-2031, lễ hội Mẫu diễn ra ở Huế.",
    "Ngày 22.12.2031, lễ hội Mẫu diễn ra ở Huế.",
    "Lễ hội Mẫu thường tổ chức vào cuối năm, nhưng năm sau sẽ hoãn.",
    "Lễ hội Mẫu diễn ra ở Huế vào tháng 9 năm 2030.",
    "Lễ hội Mẫu ở Huế không phải là lễ hội của Huế mà là lễ hội của Đà Nẵng.",
    "Lễ hội Mẫu không phải là lễ hội của Huế.",
    "Lễ hội Mẫu không gắn với Huế.",
    "Lễ hội Mẫu không diễn ra ở Huế.",
    "Lễ hội Mẫu chưa từng được tổ chức ở Huế.",
    "Chưa có bằng chứng cho thấy lễ hội Mẫu gắn với Huế.",
    "Thông tin lễ hội Mẫu ở Huế chưa được xác minh.",
    "Lễ hội Mẫu dự kiến tổ chức tại Huế vào tháng 12 năm 2030.",
    "Lễ hội Mẫu sẽ diễn ra ở Huế.",
    "Lễ hội Mẫu có phải là lễ hội ở Huế không?",
])
def test_notice_never_supplies_an_example_or_its_citation(value):
    assert not festival_example_supported(value)
    rejected = _profile("notice", value)
    good = _profile("other", "Ngày hội Khác là một sinh hoạt văn hóa của Huế.")
    expected = cultural_festival_profile(PLACE, [good])
    assert expected and expected["sources"] == good["sources"]
    assert cultural_festival_profile(PLACE, [rejected]) is None
    for rows in ([good, rejected], [rejected, good]):
        assert cultural_festival_profile(PLACE, rows) == expected


@pytest.mark.parametrize("value", [
    "Lễ hội Mẫu là lễ hội truyền thống ở Huế, nhưng không diễn ra vào mùa hè.",
    "Lễ hội Mẫu gắn với Huế, thường được tổ chức vào cuối năm.",
    "Lễ hội Mẫu gắn với Huế từ năm 1802, tổ chức vào mùa xuân hằng năm.",
    "Lễ hội Mẫu ở Huế không được tổ chức tại cung điện mà tại bờ sông.",
    "Lễ hội Mẫu ở Huế không phải là lễ hội cung đình mà là lễ hội dân gian của Huế.",
    "Lễ hội Mẫu là lễ hội truyền thống của Huế, không chỉ là dịp giao lưu.",
    "Festival Mẫu không những gắn với Huế mà còn thu hút du khách.",
    "Không gian lễ hội Mẫu gắn với văn hóa Huế.",
    "Lễ hội Mẫu ở Huế có nghi thức sắp xếp lễ vật.",
    "Lễ hội Mẫu là một phần không thể thiếu trong đời sống văn hóa Huế.",
])
def test_affirmative_profile_keeps_original_wording_and_evidence(value):
    assert festival_example_supported(value)
    row = _profile("sample", value)
    result = cultural_festival_profile(PLACE, [row])
    assert result["answer"] == value and result["data_status"] == "VERIFIED"
    assert result["knowledge_evidence"][0]["claim_ids"] == [row["knowledge_id"]]


def test_same_slot_denial_still_conflicts():
    yes = _profile("yes", "Lễ hội Mẫu gắn với Huế.", slot="sample")
    no = _profile("no", "Lễ hội Mẫu không gắn với Huế.", slot="sample")
    for rows in ([yes, no], [no, yes]):
        assert cultural_festival_profile(PLACE, rows) is None


def test_post_event_cancellation_remains_available_for_an_outcome_question():
    row = claim("mock:cancel", PLACE["entity_id"], PLACE["name"], "topic:19",
                "FESTIVAL_OUTCOME", "Cuộc đua ghe của lễ hội Giả Lập tại Huế đã bị hủy.")
    row["festival_outcome"] = {
        "festival_id": "mock:event", "name": "Giả Lập", "activity": "BOAT_RACE",
        "evidence_kind": "POST_EVENT_REPORT", "outcome": "CANCELED", "year": 2024,
        "edition_start": "2024-05-01", "edition_end": "2024-05-02",
        "activity_date": "2024-05-01", "report_date": "2024-05-02",
    }
    assert cultural_festival_profile(PLACE, [row]) is None
    result, _ = festival_outcome("Lễ hội Giả Lập tại Huế ngày 01/05/2024 có đua ghe không?",
                                 locality=PLACE, rows=[row], today=date(2024, 5, 3))
    assert result and result["answer"] == row["value"]


@pytest.mark.parametrize("stamp", [
    "22 / 12 / 2031", "22-12-2031", "22 – 12 – 2031", "22–12–2031",
    "22 - 12 - 2031", "22 tháng 12, 2031", "22 tháng 12/2031", "2031/12/22",
    "2031.12.22", "2031 – 12 – 22", "22\u00a0/\u00a012 / 2031", "22 — 12 — 2031",
    "22. 12. 2031", "22 tháng 12 năm 2031", "31/02/2031", "22/12-2031",
])
def test_calendar_not_a_standing_profile(stamp):
    text = f"Ngày {stamp}, lễ hội Mẫu diễn ra ở Huế."
    assert not festival_example_supported(text)
    assert cultural_festival_profile(PLACE, [_profile("date", text)]) is None


@pytest.mark.parametrize("year", [1802, 1999, 2000, 2010, 2025])
@pytest.mark.parametrize("verb", ["được tổ chức hằng năm", "diễn ra vào mùa xuân hàng năm"])
def test_annual_origins_use_reference_date(year, verb):
    value = f"Lễ hội Mẫu gắn với Huế từ năm {year}, {verb}."
    row = _profile("origin", value)
    day = date(year + 1, 1, 1)
    assert festival_example_supported(value, today=day)
    result = cultural_festival_profile(PLACE, [row], today=day)
    assert result and result["answer"] == value
    assert result["knowledge_evidence"][0]["claim_ids"] == ["mock:origin"]
    for at in (date(year - 1, 12, 31), date(year, 12, 31)):
        assert not festival_example_supported(value, today=at)
        assert cultural_festival_profile(PLACE, [row], today=at) is None


@pytest.mark.parametrize("value", [
    "Lễ hội Mẫu gắn với Huế từ năm 2031, được duy trì hằng năm.",
    "Lễ hội Mẫu gắn với Huế từ năm 2026, được duy trì hằng năm.",
    "Lễ hội Mẫu gắn với Huế từ năm 2000, tổ chức hằng năm. Lịch mới ngày 2031/12/22.",
    "Lễ hội Mẫu gắn với Huế từ năm 2000, tổ chức hằng năm từ năm 2031.",
    "Lễ hội Mẫu gắn với Huế từ năm 2000, tổ chức hằng năm. Khai mạc năm 2031.",
    "Lễ hội Mẫu gắn với Huế từ năm 2000, tổ chức một lần vào mùa xuân.",
    "Lễ hội Mẫu gắn với Huế từ năm 2000, đã ngừng tổ chức hằng năm.",
    "Lễ hội Mẫu gắn với Huế từ năm 2000, diễn ra hằng năm vào ngày 22 / 12 / 2031.",
])
def test_origin_never_hides_a_schedule_or_unsupported_claim(value):
    assert not festival_example_supported(value, today=date(2026, 12, 1))
    assert cultural_festival_profile(PLACE, [_profile("mixed", value)], today=date(2026, 12, 1)) is None


@pytest.mark.parametrize("value", [
    "Tháng 12/2031, lễ hội Mẫu diễn ra ở Huế.",
    "Tháng 12-2031, lễ hội Mẫu diễn ra ở Huế.",
    "Tháng 12.2031, lễ hội Mẫu diễn ra ở Huế.",
    "Tháng 12, 2031, lễ hội Mẫu diễn ra ở Huế.",
    "Lễ hội Mẫu kỳ 2031 được tổ chức tại Huế.",
    "Lễ hội Mẫu mùa 2031 được tổ chức tại Huế.",
    "Lễ hội Mẫu lần thứ 5 (2031) được tổ chức tại Huế.",
    "Lễ hội Mẫu 2031 được tổ chức tại Huế.",
    "Lễ hội Mẫu kỳ 2031 tại Huế.",
    "Festival Mẫu–2031 là ngày hội tại Huế.",
    "Ngày hội Mẫu (2031 – 2032) ở Huế.",
    "Lễ hội Mẫu gắn với Huế từ năm 2000, tổ chức hằng năm. Kỳ mới tháng 12 ⁄ 2031.",
    "Theo tài liệu xuất bản năm 2025, lễ hội Mẫu kỳ 2031 gắn với Huế.",
    "Tháng 12/2026, lễ hội Mẫu diễn ra ở Huế.",
    "Theo tài liệu xuất bản năm 2026, lễ hội Mẫu kỳ 2031 gắn với Huế.",
    "Theo tài liệu xuất bản năm 2031, lễ hội Mẫu gắn với Huế.",
    "Lễ hội Mẫu 2031 tại Huế thu hút 3000 du khách.",
])
def test_edition_year_never_supplies_a_local_profile(value):
    today = date(2026, 1, 1)
    notice = _profile("notice", value)
    other = _profile("other", "Ngày hội Khác gắn với Huế.")
    assert not festival_example_supported(value, today=today)
    assert cultural_festival_profile(PLACE, [notice], today=today) is None
    result = cultural_festival_profile(PLACE, [notice, other], today=today)
    assert result == cultural_festival_profile(PLACE, [other], today=today)
    assert result["sources"] == other["sources"]


@pytest.mark.parametrize("value", [
    "Theo tài liệu xuất bản năm 2025, lễ hội Mẫu là một lễ hội truyền thống ở Huế.",
    "Theo báo cáo tháng 12/2025, lễ hội Mẫu gắn với Huế.",
    "Theo tài liệu xuất bản năm 2026, lễ hội Mẫu gắn với Huế.",
    "Lễ hội Mẫu ở Huế thường thu hút hơn 3000 du khách.",
    "Lễ hội Mẫu ở Huế được tổ chức hằng năm với 2031 người tham gia.",
    "Lễ hội Mẫu ở Huế có 12031 người tham gia.",
])
def test_source_year_and_attendance_are_not_edition_years(value):
    today = date(2026, 1, 1)
    row = _profile("background", value)
    assert festival_example_supported(value, today=today)
    result = cultural_festival_profile(PLACE, [row], today=today)
    assert result["answer"] == value and result["sources"] == row["sources"]


@pytest.mark.parametrize("phrase", [
    "thu hút tới 3000 du khách mỗi năm",
    "thu hút tới 3000 khán giả mỗi năm",
    "ghi nhận 3100 lượt khán giả",
    "đón tiếp 2031 khán giả",
    "thu hút đến 2031 lượt khách",
    "đón xấp xỉ 3200 người",
    "đón tiếp lên tới 3200 khách",
    "quy tụ gần 5000 nghệ nhân",
    "quy tụ trên 3000 diễn viên",
    "có đến 2031 vận động viên",
    "thu hút tới 2031 lượt du khách và quy tụ xấp xỉ 3200 nghệ sĩ",
    "không chỉ quy tụ đến 3200 nghệ nhân mà còn mời nhiều đại biểu",
])
def test_attendance_keeps_the_original_text_and_source(phrase):
    value = f"Lễ hội Mẫu là lễ hội truyền thống ở Huế, {phrase}."
    row = _profile("count", value)
    today = date(2026, 1, 1)
    assert festival_example_supported(value, today=today)
    result = cultural_festival_profile(PLACE, [row], today=today)
    assert result["answer"] == value and result["sources"] == row["sources"]


@pytest.mark.parametrize("value", [
    "Lễ hội Mẫu kỳ 2031 ở Huế thu hút tới 2031 người.",
    "Lễ hội Mẫu kỳ 2031 ở Huế thu hút tới 2031 khán giả.",
    "Lễ hội Mẫu tại Huế thu hút 3000 khán giả vào tháng 12/2031.",
    "Lễ hội Mẫu ở Huế không thu hút tới 3000 khán giả.",
    "Lễ hội Mẫu tại Huế thu hút đến 3000 người. Kỳ tiếp theo tháng 12/2031.",
    "Lễ hội Mẫu ở Huế đón xấp xỉ 2031 du khách, kỳ 2026.",
    "Đến 2031 người dân Huế tổ chức lễ hội Mẫu ở Huế.",
    "Lễ hội Mẫu ở Huế không thu hút tới 3000 người.",
    "Lễ hội Mẫu chưa từng đón đến 2031 lượt du khách ở Huế.",
    "Lễ hội Mẫu không có 3000 du khách tại Huế.",
    "Lễ hội Mẫu ở Huế không thu hút 1500 du khách.",
    "Lễ hội Mẫu tại Huế thu hút 2031.",
])
def test_attendance_never_hides_a_year_or_denial(value):
    today = date(2026, 1, 1)
    assert not festival_example_supported(value, today=today)
    assert cultural_festival_profile(PLACE, [_profile("count", value)], today=today) is None
