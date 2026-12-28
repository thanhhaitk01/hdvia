"""Test topic scope on a stopped synthetic ledger. All names and sources are fixtures."""
import pytest

from knowledge_recognition import recognize
from selfqa_catalog import catalog
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim

BASE = list(catalog())
PLAN, GUIDE, HOW = (BASE[n - 1] for n in (9, 10, 28))
TOUR = 'topic:40'
FAQ = 'topic:36/site_interpretation'
TEXTS = {
    "history": "Nếu thích lịch sử, có thể ưu tiên Bảo tàng Ví Dụ. Thử quan sát các hình người trên đá.",
    "caves": "Nếu thích hang động và cảnh quan, có thể ưu tiên Núi Mẫu. Hãy chú ý ánh sáng qua vòm đá.",
    "city": "Nếu muốn ngắm phố, có thể chọn ven Sông Ví Dụ để quan sát những cây cầu.",
}
EXAMPLE = "Ví dụ luyện thuyết minh tại bảo tàng. Hiện vật mô phỏng được làm từ đá."
COMMON = ("Theo cổng du lịch địa phương năm 2023, khách thường hỏi nên đi đâu vào buổi tối. "
          "Có thể gợi ý ngắm các cây cầu từ bờ sông.")


def fixture(text, key="demo", facet=TOUR, subject="dst:da-nang", place="Đà Nẵng"):
    row = claim("qa-" + key, subject, place, facet, "TOURISM" if facet == TOUR else "GUIDE",
                text, "https://example.invalid/" + key)
    row["claim_slot"] = key
    return row


def run(answer, q, rows):
    with offline():
        return answer(q, rows)


@pytest.mark.parametrize("q,expected", [
    (PLAN, {"history", "caves", "city"}),
    (HOW, {"history", "caves", "city"}),
    ("Nếu thích lịch sử, " + PLAN, {"history"}),
    ("Nếu thích hang động, " + PLAN, {"caves"}),
    ("Nếu thích hang động và cảnh quan, " + PLAN, {"caves"}),
    ("Nếu muốn ngắm phố, " + PLAN, {"city"}),
    ("Du khách thích lịch sử nên trải nghiệm Đà Nẵng như thế nào và điểm nào đáng ưu tiên?", {"history"}),
    ("Tôi thích lịch sử, ở Đà Nẵng nên ưu tiên điểm nào?", {"history"}),
    ("Nếu thích hang động, nên ưu tiên điểm nào ở Đà Nẵng?", {"caves"}),
    ("Nếu không thích lịch sử, " + PLAN, {"caves", "city"}),
    ("Tôi không thích hang động, nên ưu tiên điểm nào ở Đà Nẵng?", {"history", "city"}),
    ("Tôi muốn ngắm phố, ở Đà Nẵng nên ưu tiên điểm nào?", {"city"}),
])
def test_filter_by_interest_before_ranking(answer_frozen, q, expected):
    rows = [fixture(t, k) for k, t in TEXTS.items()]
    rows.append(fixture("Các mốc lịch sử mô phỏng.", "extra", "topic:09"))
    result = run(answer_frozen, q, rows)
    assert result["intent"] == "TOURISM"
    assert result["data_status"] == "VERIFIED"
    assert {t for t,v in TEXTS.items() if v in result["answer"]} == expected
    assert "mốc lịch sử mô phỏng" not in result["answer"]
    assert {r["claim_key"] for r in result["knowledge_evidence"]} == {TOUR}
    assert {v for r in result["knowledge_evidence"] for v in r["source_urls"]} == {
        "https://example.invalid/" + k for k in expected}


@pytest.mark.parametrize("index", [i for i,q in enumerate(BASE, 1) if "trải nghiệm" in q.lower()])
def test_overview_is_not_a_specific_visit(answer_frozen, index):
    q = BASE[index-1]
    assert "trải nghiệm" in q.lower()
    ent, = recognize(q)["entities"]
    text = "Đây là một điểm đến đẹp, được nhiều người yêu thích."
    row = fixture(text, "general", TOUR, ent["entity_id"], ent["name"])
    result = run(answer_frozen, q, [row])
    assert result["data_status"] != "VERIFIED"
    assert result.get("answer_scope_gaps")


@pytest.mark.parametrize("value", [
    TEXTS["caves"], "Nếu thích lịch sử, có thể ưu tiên một điểm đến.",
    "Nếu thích lịch sử, có thể ưu tiên Bảo tàng Ví Dụ.",
    TEXTS["history"] + " Lịch mở cửa hôm nay là 8 giờ.",
    TEXTS["history"] + " Giá vé 100.000 đồng.",
    TEXTS["history"] + " Nơi đây đứng đầu bảng xếp hạng.",
    TEXTS["history"] + " " + TEXTS["caves"],
])
def test_unrelated_or_unsuitable_claim_not_offered(answer_frozen, value):
    result = run(answer_frozen, "Nếu thích lịch sử, " + PLAN, [fixture(value, "history")])
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
    assert value not in result["answer"]


@pytest.mark.parametrize("alter", [{"entity_id":"dst:hue"}, {"status":"REVOKED"},
    {"sources":[]}, {"publication_authorized":False}, {"domain":"HISTORY"}])
def test_visit_authority_unchanged(answer_frozen, alter):
    result = run(answer_frozen, PLAN, [dict(fixture(TEXTS["history"]), **alter)])
    assert TEXTS["history"] not in result["answer"]
    assert result["data_status"] != "VERIFIED"


@pytest.mark.parametrize("q", [GUIDE, "Câu hỏi du khách thường hỏi về Đà Nẵng",
    "Những câu hỏi thường gặp về Đà Nẵng dành cho HDV"])
def test_faq_example_is_not_a_frequency_estimate(answer_frozen, q):
    result = run(answer_frozen, q, [fixture(EXAMPLE, "example", FAQ)])
    assert EXAMPLE in result["answer"]
    assert result["data_status"] == "PARTIAL" and result["answer_scope_gaps"]
    assert result["cognition"]["complete"] is False
    assert "tần suất" in result["answer"]


def test_preserve_historical_source_scope(answer_frozen):
    result = run(answer_frozen, GUIDE, [fixture(COMMON, "common", FAQ), fixture(EXAMPLE, "example", FAQ)])
    assert COMMON not in result["answer"] and EXAMPLE in result["answer"]
    assert "2023" not in result["answer"] and "hiện nay" in result["answer"]
    assert result["data_status"] == "PARTIAL"
    assert {r["claim_key"] for r in result["knowledge_evidence"]} == {FAQ}


@pytest.mark.parametrize("q", ["Tối nay ở Đà Nẵng nên đi đâu?", "Đà Nẵng giá vé hôm nay?",
    "Lịch trình diễn cầu ở Đà Nẵng tối nay?", "Lịch sử ở Đà Nẵng và Huế?"])
def test_live_requests_do_not_use_static_recommendations(answer_frozen, q):
    result = run(answer_frozen, q, [fixture(COMMON, "common", FAQ), fixture(TEXTS["history"])])
    assert COMMON not in result["answer"] and TEXTS["history"] not in result["answer"]


@pytest.mark.parametrize("q", [PLAN, HOW, "Nếu thích hang động, " + PLAN])
def test_proper_name_does_not_negate_a_recommendation(answer_frozen, q):
    value = "Nếu thích hang động và cảnh quan, có thể ưu tiên Núi Mẫu. Ở động Huyền Không, hãy chú ý cách ánh sáng rọi qua vòm đá."
    result = run(answer_frozen, q, [fixture(value)])
    assert result["data_status"] == "VERIFIED" and value in result["answer"]


@pytest.mark.parametrize("q", [PLAN, HOW])
def test_open_request_can_use_a_specific_site_without_an_interest_label(answer_frozen, q):
    value = "Có thể ghé Bảo tàng Ví Dụ để quan sát các hình người trên đá."
    result = run(answer_frozen, q, [fixture(value)])
    assert result["data_status"] == "VERIFIED" and value in result["answer"]


@pytest.mark.parametrize("extra", ["2023-11-20", "2022-11-20", "2023-11-45", "", None])
def test_historical_attribution_requires_same_dated_source(answer_frozen, extra):
    row = fixture(COMMON, "common", FAQ)
    row["provenance"][0].update(published_at=extra, source="Cổng du lịch địa phương")
    result = run(answer_frozen, GUIDE, [row])
    assert "hiện nay" in result["answer"]
    assert result["data_status"] == ("VERIFIED" if extra == "2023-11-20" else "UNKNOWN")


@pytest.mark.parametrize("variant", ["wrong_url", "wrong_source", "wrong_entity", "revoked"])
def test_unrelated_faq_sources_cannot_establish_frequency(answer_frozen, variant):
    row = fixture(COMMON, "common", FAQ)
    row["provenance"][0].update(published_at="2023-11-20", source="Cổng du lịch địa phương")
    if variant == "wrong_url":
        row["provenance"][0]["url"] = "https://example.invalid/other"
    if variant == "wrong_source":
        row["provenance"][0]["source"] = "Một trang khác"
    if variant == "revoked":
        row["status"] = "REVOKED"
    if variant == "wrong_entity":
        row["entity_id"] = "dst:other"
    result = run(answer_frozen, GUIDE, [row, fixture(EXAMPLE, "example", FAQ)])
    assert result["data_status"] != "VERIFIED"


@pytest.mark.parametrize("text", [
    "Nếu thích lịch sử, có thể ưu tiên Bảo tàng Ví Dụ để xem đồ cổ lúc 20:00.",
    "Nếu thích lịch sử, có thể ưu tiên Bảo tàng Ví Dụ để xem đồ cổ. Giá vào cửa 100k.",
    "Nếu thích lịch sử, có thể ưu tiên Bảo tàng Ví Dụ để xem đồ cổ. Mở từ 8h.",
    "Nếu thích lịch sử, có thể ưu tiên Bảo tàng Ví Dụ để xem đồ cổ. Ngày mai sẽ mở.",
    "Nếu thích lịch sử, có thể ưu tiên một bảo tàng để xem hiện vật.",
])
def test_unscoped_operational_facts_not_shown(answer_frozen, text):
    result = run(answer_frozen, PLAN, [fixture(text)])
    assert not result["knowledge_evidence"] and text not in result["answer"]


@pytest.mark.parametrize("site", ["Bảo tàng gần đây", "Bảo tàng nào đó", "Bảo tàng địa phương",
                                  "Bảo tàng", "một bảo tàng", "Bảo tàng trong khu vực"])
def test_common_noun_is_not_a_named_attraction(answer_frozen, site):
    text = f"Nếu thích lịch sử, có thể ưu tiên {site} để quan sát hình người trên đá."
    result = run(answer_frozen, PLAN, [fixture(text)])
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


def dated(text, key="dated"):
    row = fixture(text, key, FAQ)
    row["provenance"][0].update(published_at="2023-11-20", source="Cổng du lịch địa phương")
    return row


@pytest.mark.parametrize("sentence", [
    "Khách thường hỏi hiện vật này bao nhiêu tuổi. Có thể giải thích tại chỗ.",
    "Theo cổng du lịch địa phương năm 2023, 90% khách thường hỏi về tuổi hiện vật. Có thể xem tại chỗ.",
    "Theo cổng du lịch địa phương năm 2023, khách thường hỏi nhất về giá. Có thể xem tại chỗ.",
    "Theo cổng du lịch địa phương năm 2023, khách thường hỏi về lịch mở cửa. Có thể xem tại chỗ.",
])
def test_one_source_cannot_lend_frequency_to_another_claim(answer_frozen, sentence):
    result = run(answer_frozen, GUIDE, [dated(COMMON), dated(sentence, "unrelated")])
    assert COMMON in result["answer"] and sentence not in result["answer"]
    assert "https://example.invalid/unrelated" not in {
        url for row in result["knowledge_evidence"] for url in row["source_urls"]}


def test_source_after_reported_question(answer_frozen):
    text = ("Khách có thể hỏi buổi tối nên đi đâu. Cổng du lịch địa phương từng mô tả đây là câu "
            "thường gặp năm 2023. HDV có thể gợi ý ngắm các cây cầu.")
    result = run(answer_frozen, GUIDE, [dated(text)])
    assert result["data_status"] == "VERIFIED"
    assert text in result["answer"] and "hiện nay" in result["answer"]


@pytest.mark.parametrize("index", [i for i,q in enumerate(BASE, 1) if "du khách thường hỏi" in q.lower()])
def test_guide_examples_cannot_be_upgraded_by_geography(answer_frozen, index):
    q = BASE[index-1]
    ent, = recognize(q)["entities"]
    row = fixture(EXAMPLE, "practice", FAQ, ent["entity_id"], ent["name"])
    result = run(answer_frozen, q, [row])
    assert result["data_status"] == "PARTIAL"
    assert result["answer_scope_gaps"] and EXAMPLE in result["answer"]

def editorial():
    text = ("Gợi ý hỏi đáp cho HDV (không phải thống kê tần suất câu hỏi của khách).\n"
            "• Hiện vật A có gì đặc biệt? Các chi tiết chạm khắc mô phỏng hình lá cây.\n"
            "• Hiện vật B làm bằng vật liệu gì? Mẫu được chế tác bằng đá.")
    row = fixture(text, "editorial", FAQ)
    row.update(verification_method="MANUAL_AUTHORITATIVE_SOURCE_REVIEW",
               evidence_grade="AUTHORITATIVE_SOURCE_SCOPED",
               scope="Gợi ý thuyết minh, không phải khảo sát khách")
    return row


def test_editorial_packet_remains_explicitly_outside_frequency_claims(answer_frozen):
    row = editorial()
    result = run(answer_frozen, GUIDE, [row])
    assert result["data_status"] == "VERIFIED"
    assert "không phải thống kê tần suất" in result["answer"]
    assert result["cognition"]["faq_basis"] == "REVIEWED_EXAMPLES_ONLY"


@pytest.mark.parametrize("alter", [
    {"scope":"khảo sát người dân"}, {"evidence_grade":"UNREVIEWED"},
    {"verification_method":""}, {"publication_status":"REVIEW_REQUIRED"},
    {"publication_authorized":False}, {"topic_id":"topic:40"},
])
def test_editorial_label_cannot_lift_a_hold(answer_frozen, alter):
    result = run(answer_frozen, GUIDE, [dict(editorial(), **alter)])
    assert result["data_status"] != "VERIFIED"


@pytest.mark.parametrize("extra", [
    " Khách thường hỏi các câu này.", " 85% khách chọn nơi này.",
    " Câu hỏi thường gặp nhất của du khách.", " Lịch diễn hôm nay lúc 20:00.",
])
def test_disclaimer_cannot_override_an_incompatible_fact(answer_frozen, extra):
    row = editorial()
    row["value"] += extra
    result = run(answer_frozen, GUIDE, [row])
    assert result["data_status"] != "VERIFIED"
    assert extra not in result["answer"]


@pytest.mark.parametrize("extra", [
    " Giá vé hiện nay 650.000 đồng.", " Chín trên mười khách hỏi như vậy.",
    " Khách rất hay thắc mắc điều này.",
])
def test_header_also_obeys_guide_example_limits(answer_frozen, extra):
    row = editorial()
    row["value"] = row["value"].replace("\n", extra+"\n", 1)
    result = run(answer_frozen, GUIDE, [row])
    assert not result["knowledge_evidence"]
    assert extra not in result["answer"]


@pytest.mark.parametrize("extra", [
    " Giá 150 nghìn.", " Phí vào cửa 100 nghìn đồng.", " Tạm ngừng đón khách.",
    " Mở lúc tám giờ mỗi ngày.", " Miễn phí đến cuối tháng.", " Vé 100000đ.",
    " Sau đó nên ghé Núi Mẫu để khám phá hang động.",
])
def test_static_visit_drops_mixed_recommendations(answer_frozen, extra):
    result = run(answer_frozen, "Tôi thích lịch sử, " + PLAN, [fixture(TEXTS["history"] + extra)])
    assert result["data_status"] == "UNKNOWN"
    assert not result["knowledge_evidence"]


@pytest.mark.parametrize("prefix", ["Nếu tôi không thích", "Nhóm không thích", "Không mê"])
def test_exclusions_with_explicit_subjects(answer_frozen, prefix):
    rows = [fixture(t, k) for k, t in TEXTS.items()]
    result = run(answer_frozen, prefix + " lịch sử, " + PLAN, rows)
    assert result["data_status"] == "VERIFIED"
    assert {k for k,t in TEXTS.items() if t in result["answer"]} == {"caves","city"}


@pytest.mark.parametrize("admin", ["thành phố", "tỉnh"])
def test_admin_name_is_not_live_visitor_information(answer_frozen, admin):
    row = editorial()
    row["value"] = row["value"].replace(
        "cho HDV (", f"để HDV chuẩn bị thuyết minh về du lịch {admin} Đà Nẵng hiện nay (", 1)
    result = run(answer_frozen, GUIDE, [row])
    assert result["data_status"] == "VERIFIED"
    assert result["cognition"]["faq_basis"] == "REVIEWED_EXAMPLES_ONLY"
    assert "không phải thống kê tần suất" in result["answer"]


@pytest.mark.parametrize("suffix", [
    "thành phố Huế hiện nay", "thành phố Đà Nẵng hiện nay mở cửa",
    "thành phố Đà Nẵng giá 100000đ hiện nay", "khu du lịch hiện nay",
    "thành phố Đà Nẵng miễn phí hiện nay",
])
def test_admin_qualifier_does_not_clear_other_live_headers(answer_frozen, suffix):
    row = editorial()
    row["value"] = row["value"].replace(
        "cho HDV (", f"để HDV chuẩn bị thuyết minh về du lịch {suffix} (", 1)
    result = run(answer_frozen, GUIDE, [row])
    assert not result["knowledge_evidence"] and result["data_status"] != "VERIFIED"


def test_admin_qualifier_does_not_excuse_time_sensitive_body(answer_frozen):
    row = editorial()
    row["value"] = row["value"].replace(
        "cho HDV (", "để HDV chuẩn bị thuyết minh về du lịch thành phố Đà Nẵng hiện nay (", 1)
    row["value"] += " Hiện nay giá vé 120.000 đồng."
    assert not run(answer_frozen, GUIDE, [row])["knowledge_evidence"]
