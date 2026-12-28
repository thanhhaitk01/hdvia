"""Local cultural profiles must coexist with unrelated stopped-QA receipts."""
import pytest

from knowledge_recognition import recognize
from qa.release_reference_cases import CASES
from qa.reviewed_inputs import checked_records
from self_qa_loop import evaluate_case, evidence_layer
from selfqa_catalog import catalog
from test_dated_local_facets import measure
from test_explicit_evidence_scope import SOURCE, WHEN, isolated, provider_receipt
from test_reviewed_answer_scopes import answer_frozen, claim
from test_reviewed_inputs import WEATHER

STATIC = [(q, "EVENT") for q in catalog() if "sự kiện hoặc lễ hội quan trọng" in q]
STATIC += [(q, "FESTIVAL") for q in catalog() if "Lễ hội hoặc sự kiện văn hóa" in q]
UPCOMING = [q for q in catalog() if "sự kiện sắp tới" in q]


def profile(question):
    entity, = recognize(question)["entities"]
    text = f'Lễ hội Mẫu là một lễ hội văn hóa gắn với {entity["name"]} trong mô phỏng.'
    row = claim("mock:festival", entity["entity_id"], entity["name"], "topic:19", "FESTIVAL", text)
    return dict(row, festival_evidence_kind="CULTURAL_PROFILE")


def weather_scope(*extra):
    weather = provider_receipt(WEATHER, "scope", "Thời tiết giả lập tại Huế.")
    return checked_records(dict(provider_sources=[SOURCE], provider_receipts=[weather, *extra],
                                media_sources=[], media_receipts=[]), WHEN)


@pytest.mark.parametrize("question,domain", STATIC)
def test_other_provider_preserves_local_festival_evidence(isolated, measure, question, domain):
    assert len(STATIC) == 16 and evidence_layer(question, domain) == "STABLE_KNOWLEDGE"
    row = profile(question)
    baseline, original = measure(question, domain, [row])
    assert original["ok"] and baseline["data_status"] == "VERIFIED"
    with weather_scope():
        result, verdict = measure(question, domain, [row])
    assert verdict["ok"], verdict["failures"]
    assert result["data_status"] == "VERIFIED" and row["value"] in result["answer"]
    assert result["knowledge_evidence"] == baseline["knowledge_evidence"]
    assert not result.get("operational_evidence")


def test_hue_reference_keeps_local_profile(isolated, answer_frozen):
    # Exercise routing only. A fictional claim cannot establish reference acceptance.
    question = CASES["hue-festival-culture"].question
    row = profile(question)
    assert answer_frozen(question, [row])["data_status"] == "VERIFIED"
    assert answer_frozen(question, [dict(row, status="REVOKED")])["data_status"] == "UNKNOWN"
    with weather_scope():
        result = answer_frozen(question, [row])
        withdrawn = answer_frozen(question, [dict(row, status="REVOKED")])
    assert result["data_status"] == "VERIFIED" and row["value"] in result["answer"]
    assert withdrawn["data_status"] == "UNKNOWN" and row["value"] not in withdrawn["answer"]


@pytest.mark.parametrize("question", UPCOMING)
def test_upcoming_events_still_require_matching_observation(isolated, answer_frozen, question):
    assert len(UPCOMING) == 8 and evidence_layer(question, "FESTIVAL") == "DYNAMIC_OR_OPERATIONAL"
    row = profile(question)
    with weather_scope():
        missing = answer_frozen(question, [row])
        assert missing["data_status"] == "UNKNOWN" and row["value"] not in missing["answer"]
        assert not evaluate_case(question, "FESTIVAL", missing, review_time=WHEN)["ok"]
    event = provider_receipt(question, "scope", f'Lễ hội giả lập tại {row["entity"]} lúc 18 giờ ở sân khấu Mẫu.',
                             domain="FESTIVAL", receipt_id="mock:event")
    with weather_scope(event):
        result = answer_frozen(question, [row])
        assert result["data_status"] == "LIVE" and result["operational_evidence"] == [event]
        assert evaluate_case(question, "FESTIVAL", result, review_time=WHEN)["ok"]


@pytest.mark.parametrize("question", [
    "Cuối tuần này ở Huế có lễ hội nào?",
    "Huế sắp có lễ hội nào?",
    "Lễ hội nào sẽ có ở Huế?",
    "Ngày kia ở Huế có lễ hội nào?",
    "Ngày mốt ở Huế có lễ hội nào?",
    "Tối nay ở Huế có lễ hội nào?",
    "Trong 24h tới ở Huế có lễ hội nào?",
    "Trong 24 h tới ở Huế có lễ hội nào?",
    "Trong 24H tới ở Huế có lễ hội nào?",
    "Trong 48h tới ở Huế có lễ hội nào?",
    "Trong 48 h tới ở Huế có lễ hội nào?",
    "Trong 48H tới ở Huế có lễ hội nào?",
    "Trong 2 ngày nữa ở Huế có lễ hội nào?",
    "Trong 2 ngày tiếp theo ở Huế có lễ hội nào?",
    "Trong 90 phút tới ở Huế có lễ hội nào?",
    "Ba tuần nữa ở Huế có lễ hội nào?",
    "Ở Huế có lễ hội nào lúc 19:30?",
    "Lúc 19h30 ở Huế có lễ hội nào?",
    "Lúc 19 giờ 30 ở Huế có lễ hội nào?",
    "Tại Huế có lễ hội gì vào 18h?",
    "Ở Huế có lễ hội nào trong 12 tiếng đồng hồ tới?",
    "Trong vòng 36h ở Huế có lễ hội nào?",
    "Đêm nay ở Huế có lễ hội nào?",
    "Sáng mai ở Huế có lễ hội nào?",
    "Tối mai ở Huế có lễ hội nào?",
    "Trưa mai ở Huế có lễ hội nào?",
    "Chiều nay ở Huế có lễ hội nào?",
    "Thứ bảy tới ở Huế có lễ hội nào?",
    "Chủ nhật tới ở Huế có lễ hội nào?",
    "Thứ 6 này ở Huế có lễ hội nào?",
    "Trong 48 giờ tới ở Huế có lễ hội nào?",
    "Trong vòng 24 giờ tới ở Huế có lễ hội nào?",
    "Ở Huế có lễ hội gì trong 36 tiếng tới?",
    "Trong hai giờ nữa ở Huế có lễ hội nào?",
    "Năm sau tôi đi Huế xem lễ hội nào?",
    "Năm sau tôi đi Huế thì xem được lễ hội nào?",
    "Năm sau tôi đi Huế, khi đó có lễ hội nào không?",
    "Tuần sau tôi đến Huế, có lễ hội nào diễn ra?",
    "Tuần sau tôi đến Huế, lúc đó có lễ hội nào?",
    "Tuần sau tôi đến Huế, có lễ hội nào vào tuần đó?",
    "Lễ hội nào diễn ra vào cuối tuần ở Huế?",
    "Ở Huế có những lễ hội nổi bật nào vào tháng 5?",
    "Tháng tới ở Huế có những lễ hội nào?",
    "Huế có lễ hội nào vào tuần sau?",
    "Lễ hội nào sẽ diễn ra ở Huế trong ba ngày tới?",
    "Ở Huế có lễ hội gì trong 14 ngày tới?",
    "Lễ hội nào sắp được tổ chức tại Huế?",
    "Tuần tới ở Huế có sự kiện văn hóa nào?",
])
def test_relative_event_window_needs_a_schedule(isolated, answer_frozen, question):
    row = profile(question)
    def check():
        result = answer_frozen(question, [row])
        assert result["intent"] == "CURRENT_EVENTS"
        assert result["data_status"] == "UNKNOWN"
        assert not result.get("knowledge_evidence") and not result.get("operational_evidence")
        assert row["value"] not in result["answer"]
    check()
    with weather_scope():
        check()


@pytest.mark.parametrize("question", [
    "Huế có các lễ hội tiêu biểu nào?",
    "Ở Huế có những lễ hội nổi bật nào?",
    "Các lễ hội nổi bật ở Huế là gì?",
    "Huế có lễ hội truyền thống nào tiêu biểu?",
    "Những lễ hội truyền thống tiêu biểu tại Huế là gì?",
])
def test_examples_word_order_keeps_evidence_scope(isolated, answer_frozen, question):
    row = profile(question)
    baseline = answer_frozen(question, [row])
    assert baseline["data_status"] == "VERIFIED"
    with weather_scope():
        result = answer_frozen(question, [row])
        assert result["data_status"] == "VERIFIED" and result["answer"] == baseline["answer"]
        assert result["knowledge_evidence"] == baseline["knowledge_evidence"]
        assert not result.get("operational_evidence")
        assert answer_frozen(question, [dict(row, status="REVOKED")])["data_status"] == "UNKNOWN"


def test_activity_dates_do_not_override_the_requested_background():
    from tourism_temporal_policy import festival_request
    assert festival_request("Theo thông báo tuần này, lễ hội có nguồn gốc từ đâu?") == "TRADITION_OR_BACKGROUND"
    assert festival_request("Ý nghĩa của lễ hội để chuẩn bị đi tuần sau là gì?") == "TRADITION_OR_BACKGROUND"
    assert festival_request("Lễ hội đã diễn ra thế nào vào tuần này?") == "ACTUAL_OUTCOME"
    assert festival_request("Tuần này những lễ hội nào đang diễn ra?") == "IN_PROGRESS"


@pytest.mark.parametrize("question,intent", [
    ("Lập lịch trình đi Huế tuần sau để thăm lễ hội.", "ITINERARY"),
    ("Tháng tới hãy lập tour Huế có lễ hội truyền thống.", "ITINERARY"),
    ("Tháng tới, nếu trời mưa thì nên đi đâu thay cho lễ hội ở Huế?", "PLAN_B"),
    ("Tuần sau tôi đến Huế, lễ hội có nguồn gốc từ đâu?", "FESTIVAL"),
    ("Tối nay tôi đến Huế, lễ hội có nguồn gốc từ đâu?", "FESTIVAL"),
    ("Lúc 19h30 tôi đến Huế, hãy giới thiệu lễ hội truyền thống ở Huế.", "FESTIVAL"),
    ("Trong 24h tới tôi đến Huế, lễ hội có nguồn gốc từ đâu?", "FESTIVAL"),
    ("Hai ngày nữa tôi tới Huế, lễ hội có ý nghĩa gì?", "FESTIVAL"),
    ("Huế có những lễ hội nào, không hỏi lịch 24h tới?", "FESTIVAL"),
    ("Thứ bảy tới tôi đi Huế, ý nghĩa của lễ hội là gì?", "FESTIVAL"),
    ("Sáng mai hãy lập lịch trình đi Huế xem lễ hội.", "ITINERARY"),
    ("Tuần sau tôi đến Huế, hãy giới thiệu lễ hội truyền thống ở Huế.", "FESTIVAL"),
    ("Huế có những lễ hội nào, không hỏi lịch tuần sau?", "FESTIVAL"),
    ("Tuần sau tôi đi Huế. Ý nghĩa của lễ hội Mẫu là gì?", "FESTIVAL"),
])
def test_trip_window_keeps_primary_task(isolated, answer_frozen, question, intent):
    assert answer_frozen(question, [profile("Huế có lễ hội nào?")])["intent"] == intent


@pytest.mark.parametrize("question", [
    "Tối nay ở Huế có lễ hội nào?",
    "Thứ bảy tới ở Huế có lễ hội nào?",
    "Trong vòng 24 giờ tới ở Huế có lễ hội nào?",
])
def test_short_window_requires_a_current_exact_receipt(isolated, answer_frozen, question):
    row = profile(question)
    event = provider_receipt(question, "scope", "Lễ hội giả lập tại Huế lúc 18 giờ ở sân khấu Mẫu.",
                             domain="FESTIVAL", receipt_id="mock:short-window")
    # Free-form requests are outside the sealed catalogue. Check admission
    # separately from the provider selector used to answer an exact request.
    from qa.operational_evidence import provider_review_scope
    assert question not in catalog()
    with pytest.raises(ValueError, match="Invalid observation records"), weather_scope(event):
        pytest.fail("Off-catalogue observation entered the sealed set")
    with provider_review_scope([event], approved_sources=[SOURCE], serving_at=WHEN):
        result = answer_frozen(question, [row])
        assert result["data_status"] == "LIVE" and result["operational_evidence"] == [event]
        assert not result.get("knowledge_evidence") and row["value"] not in result["answer"]
    for wrong in (dict(event, valid_to=WHEN.isoformat()), dict(event, subject_ids=["dst:other"])):
        with provider_review_scope([wrong], approved_sources=[SOURCE], serving_at=WHEN):
            held = answer_frozen(question, [row])
            assert held["data_status"] == "UNKNOWN" and not held.get("operational_evidence")
            assert row["value"] not in held["answer"]


@pytest.mark.parametrize("question", [
    "Huế có những lễ hội nào?",
    "Huế có những lễ hội nào, không hỏi lịch tuần sau?",
    "Huế có các lễ hội nào, không hỏi về lịch tháng tới?",
    "Tuần sau tôi đến Huế, hãy giới thiệu lễ hội truyền thống ở Huế.",
    "Sáng mai đoàn tới Huế. Xin giới thiệu về lễ hội truyền thống tại Huế.",
])
def test_background_only_uses_local_profile_despite_weather(isolated, answer_frozen, question):
    row = profile(question)
    baseline = answer_frozen(question, [row])
    with weather_scope():
        result = answer_frozen(question, [row])
    assert result["intent"] == "FESTIVAL" and result["data_status"] == "VERIFIED"
    assert result["answer"] == baseline["answer"] and row["value"] in result["answer"]
    assert result["knowledge_evidence"] == baseline["knowledge_evidence"]
    assert result["knowledge_evidence"][0]["source_urls"] == row["sources"]
    assert not result.get("operational_evidence")


@pytest.mark.parametrize("question", [
    "Huế có những lễ hội nào, không hỏi lịch tuần sau?",
    "Tuần sau tôi đến Huế, hãy giới thiệu lễ hội truyền thống ở Huế.",
])
def test_background_still_requires_eligible_local_evidence(isolated, answer_frozen, question):
    row = profile(question)
    for unsupported in (
        profile("Hội An có lễ hội nào?"), dict(row, status="REVOKED"),
        dict(row, publication_authorized=False),
        dict(row, value="Lễ hội Mẫu không gắn với Huế."),
        dict(row, value="Lễ hội Mẫu ở Huế sẽ diễn ra vào tuần tới."),
    ):
        plain = answer_frozen(question, [unsupported])
        with weather_scope():
            scoped = answer_frozen(question, [unsupported])
        for result in (plain, scoped):
            assert result["data_status"] == "UNKNOWN" and unsupported["value"] not in result["answer"]
            assert not result.get("knowledge_evidence") and not result.get("operational_evidence")


@pytest.mark.parametrize("question", [
    "Tuần sau tôi đến Hội An, hãy giới thiệu lễ hội truyền thống ở Huế.",
    "Tuần sau tôi đến Nơi Hư Cấu, hãy giới thiệu lễ hội truyền thống ở Huế.",
    "Tuần sau tôi đến Huế, hãy giới thiệu lễ hội truyền thống ở Huế và thời tiết.",
    "Tuần sau tôi đến Huế, hãy giới thiệu lễ hội truyền thống ở Huế và giá vé.",
    "Tuần sau tôi đến Huế, hãy giới thiệu lễ hội truyền thống ở Huế diễn ra khi nào?",
    "Huế có những lễ hội nào vào tháng tới, không hỏi lịch tuần sau?",
    "Huế có những lễ hội nào, không hỏi lịch tuần sau mà hỏi lịch tuần này?",
])
def test_mixed_or_unresolved_visit_is_not_a_local_example(isolated, answer_frozen, question):
    row = profile("Huế có lễ hội nào?")
    with weather_scope():
        result = answer_frozen(question, [row])
    assert result["data_status"] not in {"VERIFIED", "LIVE", "REFERENCE"}
    assert not result.get("operational_evidence")


@pytest.mark.parametrize("question", [
    "Huế có những lễ hội nào, không hỏi lịch 24h tới?",
    "Lúc 19h30 tôi đến Huế, hãy giới thiệu lễ hội truyền thống ở Huế.",
    "Trong 24 giờ tới tôi đi Huế, hãy giới thiệu lễ hội truyền thống ở Huế.",
])
def test_short_visit_and_explicit_exclusion_keep_only_cultural_evidence(isolated, answer_frozen, question):
    row = profile(question)
    with weather_scope():
        result = answer_frozen(question, [row])
    assert result["data_status"] == "VERIFIED" and row["value"] in result["answer"]
    assert not result.get("operational_evidence")


def test_recurring_duration_and_published_time_do_not_specify_an_edition():
    from tourism_temporal_policy import festival_request
    for question in (
        "Theo bản tin lúc 19h30, lễ hội có nguồn gốc từ đâu?",
        "Lễ hội truyền thống thường kéo dài trong 2 ngày có ý nghĩa gì?",
        "Nghi lễ truyền thống lúc 19:30 có ý nghĩa gì?",
    ):
        assert festival_request(question) == "TRADITION_OR_BACKGROUND"
    assert festival_request("Hai ngày nữa tôi đến Huế, có lễ hội nào?") == "ANNOUNCED_PROGRAMME"
    assert festival_request("Lúc 19h30 tôi đến Huế, lễ hội nào đang diễn ra?") == "IN_PROGRESS"
