"""Reviewed festival profile and edition outcome scopes, using synthetic facts."""
from copy import deepcopy
from datetime import date

import pytest

from chat_context import contextualize, issue_context, read_context
from festival_outcomes import festival_outcome
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


FESTIVAL_NAME = "Đèn Vườn Mẫu"
LOCALITY = "Huế"


def _row(key, text, *, name=FESTIVAL_NAME, month=3, day="2025-04-09", start=None, end=None,
         report=None, activity, outcome="OCCURRED"):
    row = claim(f"qa:{key}", "dst:hue", LOCALITY, "topic:19", "FESTIVAL_OUTCOME", text,
                f"https://example.invalid/{key}")
    row["festival_outcome"] = {"name": name, "festival_id": "fixture:" + name,
                              "year": 2025, "lunar_month": month, "edition_start": start or day,
                              "edition_end": end or day, "activity_date": day, "activity": activity,
                              "outcome": outcome, "evidence_kind": "POST_EVENT_REPORT",
                              "report_date": report or day, "one_edition_per_year": month is None}
    return row


def _context(answer_frozen, question, rows):
    result = answer_frozen(question, rows)
    token = issue_context("qa-only-key", 1, 1, result, message=question)
    return read_context("qa-only-key", token, 1, 1)


def test_actual_festival_request_requires_explicit_name_and_edition(answer_frozen):
    row = _row("walking", "Đã rước bộ từ Điểm Mẫu đến Bến Mẫu.", activity="PROCESSION_ON_FOOT")
    with offline():
        result = answer_frozen("Lễ hội ở Huế vừa kết thúc đã có hoạt động nào thực sự diễn ra?", [row])
        assert result["intent"] == "CURRENT_EVENTS"
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
        assert "tên lễ hội" in result["answer"] and "ngày tổ chức" in result["answer"]
        result = answer_frozen(f"Lễ hội {FESTIVAL_NAME} ở Huế vừa kết thúc đã thực sự diễn ra những gì?", [row])
        assert result["data_status"] == "UNKNOWN" and "ngày tổ chức" in result["answer"]
        assert "tên lễ hội" not in result["answer"]


def test_cultural_examples_use_profiles_with_their_own_source(answer_frozen):
    question = "Huế có các lễ hội địa phương nào nổi bật?"
    profile = claim("qa:festival-profile", "dst:hue", LOCALITY, "topic:19", "FESTIVAL",
                    "Văn hóa địa phương gồm lễ hội Đèn Vườn Mẫu và lễ hội Mây Mẫu.",
                    "https://example.invalid/culture")
    profile["festival_evidence_kind"] = "CULTURAL_PROFILE"
    plan = {**profile, "knowledge_id": "qa:festival-plan", "value": "Kế hoạch dự kiến tuần này có Lịch Mẫu."}
    with offline():
        result = answer_frozen(question, [plan, profile])
        assert result["intent"] == "FESTIVAL" and result["data_status"] == "VERIFIED"
        assert result["answer"] == profile["value"] and result["sources"] == profile["sources"]
        assert answer_frozen(question, [plan])["data_status"] == "UNKNOWN"


def test_place_first_wording_preserves_an_existing_local_cultural_reference(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine

    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    row = {"id": "qa:legacy-cultural-profile", "status": "VERIFIED", "domain": "FESTIVAL",
           "source_type": "curated_official_reference", "source": "Hồ sơ mẫu",
           "verification_scope": "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY",
           "summary": "Lễ hội Mây Mẫu gắn với văn hóa địa phương.",
           "source_urls": ["https://example.invalid/legacy-profile"],
           "provenance": [{"source": "Hồ sơ mẫu", "locator": "Đoạn A",
                           "url": "https://example.invalid/legacy-profile"}]}
    monkeypatch.setattr("conversation_engine.exact_place_claims", lambda *args, **kwargs: [row])
    question = "Đà Nẵng có các lễ hội địa phương nào nổi bật?"
    with offline():
        result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["data_status"] == "REFERENCE"
    assert row["summary"] in result["answer"]


def test_typical_procession_is_a_tradition_question(answer_frozen):
    with offline():
        question = f"Lễ hội {FESTIVAL_NAME} ở Huế thường có nghi lễ rước bộ không?"
        result = answer_frozen(question, [])
        assert result["intent"] == "FESTIVAL"
        context = _context(answer_frozen, f"Tôi đang hỏi lễ hội {FESTIVAL_NAME} ở Huế.", [])
        follow = "Theo lệ thường có rước bằng thuyền không?"
        assert contextualize(follow, context)[0] == follow


def test_race_suspension_is_distinct_from_performance_and_plan(answer_frozen):
    performance = _row("performance", "Đã diễn trò với đạo cụ Mẫu.", month=None, activity="PERFORMANCE")
    race = _row("suspended-race", "Cuộc đua ghe chưa bắt đầu khi có quyết định dừng.", month=None,
                activity="BOAT_RACE", outcome="NOT_STARTED_AT_SUSPENSION")
    plan = _row("schedule", "Dự kiến đua ghe theo lịch Mẫu.", month=None, activity="BOAT_RACE")
    plan["festival_outcome"]["evidence_kind"] = "ANNOUNCED_PROGRAMME"
    question = f"Lễ {FESTIVAL_NAME} ở Huế năm 2025 có đua ghe sau màn diễn trò không?"
    with offline():
        result = answer_frozen(question, [performance, plan, race])
        assert result["data_status"] == "VERIFIED"
        assert race["value"] in result["answer"] and performance["value"] in result["answer"]
        assert set(result["sources"]) == {*performance["sources"], *race["sources"]}
        assert answer_frozen(question, [performance, plan])["data_status"] == "PARTIAL"
        eventual_race = deepcopy(race)
        eventual_race["festival_outcome"]["outcome"] = "OCCURRED"
        eventual_race["value"] = "Đã ghi nhận đua ghe tại Bến Mẫu."
        assert "thứ tự" in answer_frozen(question, [performance, eventual_race])["answer"]


def test_festival_followup_binds_the_period_and_procession_mode(answer_frozen):
    walking = _row("march-walk", "Rước bộ từ Cổng Mẫu đến Sân Mẫu.", activity="PROCESSION_ON_FOOT")
    boat = _row("july-boat", "Rước thuyền qua Bến Mẫu.", month=7, day="2025-08-30", activity="PROCESSION_BY_BOAT")
    rows = [walking, boat]
    with offline():
        prior = _context(answer_frozen, f"Tôi đang hỏi lễ hội {FESTIVAL_NAME} ở Huế.", rows)
        march, scoped, clarification = contextualize("Kỳ tháng Ba năm Ất Tỵ rước bộ qua đâu?", prior)
        assert not scoped and not clarification and FESTIVAL_NAME in march
        result = answer_frozen(march, rows)
        assert result["answer"] == walking["value"] and result["sources"] == walking["sources"]
        subsequent = _context(answer_frozen, march, rows)
        same_period = contextualize("Kỳ tháng Ba rước bộ qua đâu?", subsequent)[0]
        assert answer_frozen(same_period, rows)["answer"] == walking["value"]
        july = contextualize("Kỳ tháng Bảy âm lịch năm 2025 có rước bằng thuyền không?", subsequent)[0]
        assert answer_frozen(july, rows)["answer"] == boat["value"]
        wrong_mode = contextualize("Kỳ tháng Bảy âm lịch năm 2025 rước bộ qua đâu?", subsequent)[0]
        assert answer_frozen(wrong_mode, rows)["data_status"] == "UNKNOWN"
        switch = "Chuyển sang lễ hội Vườn Mây Mẫu, kỳ tháng Bảy năm 2025 có rước bằng thuyền không?"
        assert contextualize(switch, subsequent)[0] == switch
        cross_locality = "Ở Đà Nẵng, kỳ tháng Ba rước bộ qua đâu?"
        assert contextualize(cross_locality, subsequent, True, explicit_places=["Đà Nẵng"])[0] == cross_locality


def test_last_day_requires_evidence_of_each_ritual_even_with_edition_context(answer_frozen):
    row = _row("boat", "Rước bằng thuyền qua Cổng Mẫu.", month=7, day="2025-08-30",
               activity="PROCESSION_BY_BOAT")
    question = "Toàn bộ nghi lễ ngày cuối kỳ tháng Bảy có diễn ra đủ không?"
    with offline():
        unknown = answer_frozen(question, [row])
        assert unknown["data_status"] == "UNKNOWN" and "tên lễ hội" in unknown["answer"]
        prior = _context(answer_frozen, f"Tôi đang hỏi lễ hội {FESTIVAL_NAME} ở Huế kỳ tháng Bảy năm 2025.", [row])
        effective = contextualize(question, prior)[0]
        unknown = answer_frozen(effective, [row])
        assert unknown["data_status"] == "UNKNOWN" and not unknown["knowledge_evidence"]
        full = _row("last-day-register", "Báo cáo đối chiếu từng nghi lễ trong chương trình ngày cuối của kỳ Mẫu.",
                    month=7, day="2025-08-30", activity="LAST_DAY_PROGRAMME")
        assert answer_frozen(effective, [full])["data_status"] == "UNKNOWN"
        full["festival_outcome"]["all_activities_reviewed"] = True
        assert answer_frozen(effective, [full])["answer"] == full["value"]


def test_no_cross_edition_cross_festival_or_unreviewed_outcome(answer_frozen):
    row = _row("walking", "Đã rước bộ từ Điểm Mẫu đến Bến Mẫu.", activity="PROCESSION_ON_FOOT")
    direct = f"Lễ hội {FESTIVAL_NAME} ở Huế ngày 09/04/2025 rước bộ qua đâu?"
    other = f"Lễ hội {FESTIVAL_NAME} ở Huế ngày 10/04/2025 rước bộ qua đâu?"
    with offline():
        assert answer_frozen(direct, [row])["data_status"] == "VERIFIED"
        assert answer_frozen(other, [row])["data_status"] == "UNKNOWN"
        for edit in ({"name": "Một lễ hội Mẫu khác"}, {"report_date": "2025-04-08"}, {"report_date": "2099-04-09"},
                     {"evidence_kind": "ANNOUNCED_PROGRAMME"}, {"activity": "PROCESSION_BY_BOAT"}):
            changed = {**row, "festival_outcome": {**row["festival_outcome"], **edit}}
            assert answer_frozen(direct, [changed])["data_status"] == "UNKNOWN"
        assert answer_frozen(direct, [{**row, "publication_authorized": False}])["data_status"] == "UNKNOWN"
        conflict = _row("conflict", "Cuộc rước bộ bị hủy.", activity="PROCESSION_ON_FOOT", outcome="CANCELED")
        assert answer_frozen(direct, [row, conflict])["data_status"] == "UNKNOWN"


def _check_outcome_paths(answer_frozen, question, rows, *, status, evidence):
    with offline():
        selected, gap = festival_outcome(question, locality={"entity_id": "dst:hue"}, rows=rows,
                                         today=date(2025, 12, 13))
        engine = answer_frozen(question, rows)
    assert engine["intent"] == "CURRENT_EVENTS"
    assert engine["data_status"] == status
    for result in (engine, selected or {"answer": gap, "sources": [], "knowledge_evidence": [],
                                         "data_status": "UNKNOWN"}):
        assert result["data_status"] == status
        assert result["answer"] == engine["answer"]
        assert set(result["sources"]) == {url for row in evidence for url in row["sources"]}
        assert {row["knowledge_id"] for row in evidence} == {
            key for item in result["knowledge_evidence"] for key in item["claim_ids"]}
    return engine["answer"]


@pytest.mark.parametrize(("asked_day", "activity_day", "matches"), [
    pytest.param("ngày cuối", "2025-08-28", False, id="DAY01"),
    pytest.param("ngày cuối", "2025-08-30", True, id="DAY02"),
    pytest.param("ngày 30/08/2025", "2025-08-28", False, id="DAY03"),
    pytest.param("ngày 30/08/2025", "2025-08-30", True, id="DAY04"),
    pytest.param("ngày đầu", "2025-08-30", False, id="DAY05"),
    pytest.param("ngày đầu", "2025-08-28", True, id="DAY06"),
])
def test_festival_day_binds_activity_not_report(answer_frozen, asked_day, activity_day, matches):
    row = _row("dated-boat", "Đoàn rước thuyền qua Bến Mẫu.", month=7, day=activity_day,
               start="2025-08-28", end="2025-08-30", report="2025-08-30", activity="PROCESSION_BY_BOAT")
    question = f"Lễ hội {FESTIVAL_NAME} ở Huế kỳ tháng Bảy năm 2025 có rước thuyền vào {asked_day} không?"
    answer = _check_outcome_paths(answer_frozen, question, [row], status="VERIFIED" if matches else "UNKNOWN",
                                  evidence=[row] if matches else [])
    assert (row["value"] in answer) is matches


def test_single_day_is_both_first_and_last_and_wrong_action_stays_unconfirmed(answer_frozen):
    row = _row("one-day", "Đoàn rước thuyền qua Bến Mẫu.", day="2025-08-30", month=7,
               report="2025-08-31", activity="PROCESSION_BY_BOAT")
    plan = _row("one-day-plan", "Kế hoạch rước bộ qua Cầu Mẫu.", day="2025-08-30", month=7,
                activity="PROCESSION_ON_FOOT")
    plan["festival_outcome"]["evidence_kind"] = "ANNOUNCED_PROGRAMME"
    for asked_day in ("ngày đầu tiên", "ngày cuối cùng"):
        scope = f"Lễ hội {FESTIVAL_NAME} ở Huế kỳ tháng Bảy năm 2025"
        _check_outcome_paths(answer_frozen, f"{scope} có rước thuyền {asked_day} không?", [plan, row],
                             status="VERIFIED", evidence=[row])
        _check_outcome_paths(answer_frozen, f"{scope} có rước bộ {asked_day} không?", [plan, row],
                             status="UNKNOWN", evidence=[])


@pytest.mark.parametrize(("asked_actions", "status"), [
    pytest.param("diễn trò trước khi đua ghe", "PARTIAL", id="SEQ01"),
    pytest.param("đua ghe sau màn diễn trò", "PARTIAL", id="SEQ02"),
    pytest.param("đua ghe trước màn diễn trò", "PARTIAL", id="SEQ03"),
    pytest.param("diễn trò và đua ghe", "VERIFIED", id="SEQ04"),
])
def test_same_day_occurrence_does_not_establish_order(answer_frozen, asked_actions, status):
    show = _row("show", "Đã diễn trò tại Sân Mẫu.", month=None, report="2025-04-10", activity="PERFORMANCE")
    race = _row("race", "Đã ghi nhận đua ghe tại Bến Mẫu.", month=None, activity="BOAT_RACE")
    question = f"Lễ {FESTIVAL_NAME} ở Huế năm 2025 có {asked_actions} không?"
    answer = _check_outcome_paths(answer_frozen, question, [show, race], status=status, evidence=[show, race])
    assert show["value"] in answer and race["value"] in answer
    assert ("Chưa đủ dữ kiện để xác định thứ tự" in answer) == (status == "PARTIAL")


@pytest.mark.parametrize(("asked_actions", "verdict"), [
    ("diễn trò trước cuộc đua ghe", "Có."),
    ("đua ghe sau khi diễn trò", "Có."),
    ("đua ghe trước màn diễn trò", "Không."),
    ("diễn trò sau cuộc đua ghe", "Không."),
])
def test_sequence_direction_uses_activity_days_even_when_reports_are_reversed(answer_frozen, asked_actions, verdict):
    show = _row("show-first", "Đã diễn trò tại Sân Mẫu.", month=None, day="2025-04-09", start="2025-04-08",
                end="2025-04-11", report="2025-04-12", activity="PERFORMANCE")
    race = _row("race-later", "Đã ghi nhận đua ghe tại Bến Mẫu.", month=None, day="2025-04-10", start="2025-04-08",
                end="2025-04-11", report="2025-04-10", activity="BOAT_RACE")
    question = f"Lễ {FESTIVAL_NAME} ở Huế năm 2025 có {asked_actions} không?"
    for rows in ([show, race], [race, show]):
        answer = _check_outcome_paths(answer_frozen, question, rows, status="VERIFIED", evidence=[show, race])
        assert f"\n{verdict} Ngày hoạt động" in answer and "diễn trò diễn ra trước đua ghe" in answer


def test_relative_day_followups_keep_edition_and_replace_activity_date(answer_frozen):
    walking = _row("march", "Đoàn rước bộ qua Cổng Mẫu.", activity="PROCESSION_ON_FOOT")
    july = {"month": 7, "start": "2025-08-28", "end": "2025-08-30", "report": "2025-08-31",
            "activity": "PROCESSION_BY_BOAT"}
    first = _row("july-first", "Đoàn rước thuyền qua Bến Đầu Mẫu.", day="2025-08-28", **july)
    last = _row("july-last", "Đoàn rước thuyền qua Bến Cuối Mẫu.", day="2025-08-30", **july)
    rows = [walking, first, last]
    with offline():
        prior = _context(answer_frozen, f"Tôi đang hỏi lễ hội {FESTIVAL_NAME} ở Huế.", rows)
        for question, row in (
            ("Kỳ tháng Ba năm 2025 rước bộ qua đâu?", walking),
            ("Theo thông báo ngày 09/04/2025, kỳ tháng Bảy năm 2025 có rước thuyền ngày cuối không?", last),
            ("Còn rước thuyền ngày đầu thì sao?", first),
            ("Còn ngày 30/08/2025 có rước thuyền không?", last),
            ("Ngày đầu có rước thuyền không?", first),
        ):
            effective, scoped, clarification = contextualize(question, prior)
            assert not scoped and not clarification and FESTIVAL_NAME in effective
            assert _check_outcome_paths(answer_frozen, effective, rows, status="VERIFIED", evidence=[row]) == row["value"]
            prior = _context(answer_frozen, effective, rows)
