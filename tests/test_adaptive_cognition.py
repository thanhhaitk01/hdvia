"""Adaptive routing must not turn similarity, an alias or a partial title into proof."""
from copy import deepcopy

import pytest
from test_site_event_detail import example_row
from test_ranked_local_fields import CASES
from test_reviewed_answer_scopes import answer_frozen
from selfqa_feedback_loop import offline

TITLE = "Đền Mẫu ở Huế"
QUERY = TITLE + " được xếp hạng di tích quốc gia đặc biệt vào năm nào?"
VALUE = TITLE + " được xếp hạng di tích quốc gia đặc biệt theo Quyết định 123/QĐ-TTg ngày 29/02/2024."


def decision_row():
    row = example_row((QUERY, VALUE, "topic:16", "HERITAGE", "dst:hue", "Huế"))
    row.update(event_year=2024,event_date="2024-02-29")
    row["provenance"][0].update(source="Thủ tướng Chính phủ",date_issued="2024-02-29",
        review_method="PUBLISHER_PAGE_TEXT")
    return row


def test_exact_official_title_uses_adaptive_route_without_creating_poi(answer_frozen):
    row = decision_row()
    with offline():
        for q in (QUERY, TITLE + " được xếp hạng di tích quốc gia đặc biệt theo quyết định nào?"):
            output = answer_frozen(q, [row])
            assert output["data_status"] == "VERIFIED"
            assert output["adaptive_route"]["strategy"] == "OFFICIAL_TITLE"
            ev, = output["knowledge_evidence"]
            assert ev["fact"].startswith(VALUE) and ev["entity_id"] == "dst:hue"
            assert ev["claim_revisions"] == [{"knowledge_id":row["knowledge_id"],"revision":row["revision"]}]
            assert ev["source_urls"] == row["sources"]
            assert all(s["entity_id"] == "dst:hue" for s in output["subjects"])


def test_adaptive_official_title_never_answers_prefix_or_unverified_provenance(answer_frozen):
    row = decision_row()
    bad = [
        dict(row, publication_authorized=False),
        dict(row, event_year=2023),
        dict(row, value=VALUE.replace("Đền Mẫu", "Đền Khác")),
        dict(row, value=VALUE.replace("quốc gia đặc biệt","quốc gia")),
        dict(row, question="Giới thiệu địa danh"),
    ]
    invalid = deepcopy(row);invalid["provenance"][0]["date_issued"]="2024-02-28";bad.append(invalid)
    conflict = dict(row, knowledge_id="mock:second-decision", value=VALUE.replace("123/", "456/"))
    with offline():
        for records in [[r] for r in bad] + [[row, conflict], [conflict, row]]:
            output = answer_frozen(QUERY, records)
            assert not output["knowledge_evidence"] and output["data_status"] != "VERIFIED"
        for q in (QUERY.replace("Đền Mẫu", "Đền Khác"), QUERY.replace("Huế", "Hội An"),
                  QUERY.replace("?", " và giá vé hôm nay?"), QUERY.replace("Đền Mẫu", "Đền Mẫu và Đền Khác")):
            output = answer_frozen(q, [row])
            assert not any(e.get("claim_revisions")==[{"knowledge_id":row["knowledge_id"],"revision":row["revision"]}]
                           for e in output.get("knowledge_evidence", []))


def test_compound_adaptive_plan_combines_only_independent_fields_of_same_subject(answer_frozen):
    c1, c2 = CASES[0], CASES[3]
    a, b = example_row(c1), example_row(c2)
    b["knowledge_id"] = "mock:second"
    q = c1[0].rstrip("?") + "; " + c2[0]
    with offline():
        both = answer_frozen(q, [a,b])
        assert both["data_status"] == "VERIFIED"
        assert both["adaptive_route"]["strategy"] == "INDEPENDENT_CLAUSES"
        assert {e["claim_key"] for e in both["knowledge_evidence"]} == {c1[2],c2[2]}
        partial = answer_frozen(q, [a])
        assert partial["data_status"] == "PARTIAL"
        assert {e["claim_key"] for e in partial["knowledge_evidence"]} == {c1[2]}
        assert partial["answer_scope_gaps"]
        unsafe = answer_frozen(q + "; Giá vé hôm nay là bao nhiêu?", [a,b])
        assert unsafe.get("adaptive_route",{}).get("strategy") != "INDEPENDENT_CLAUSES"


def test_full_title_embedded_year_and_secondary_source(answer_frozen):
    title = "Đền Mẫu ở Huế và các địa điểm ghi dấu năm 1900"
    query = title + " được xếp hạng di tích quốc gia đặc biệt vào năm nào?"
    row = decision_row()
    row["question"] = query
    row["value"] = VALUE.replace(TITLE,title)
    # A second reviewed publisher need not itself issue the decision.
    second = deepcopy(row["provenance"][0])
    second.pop("date_issued")
    second.update(url="https://example.org/secondary", source="Cục Di sản văn hóa")
    row["sources"].append(second["url"])
    row["provenance"].append(second)
    with offline():
        result = answer_frozen(query,[row])
        # The separate detail checker is conservative about compound titles.
        # Keep its PARTIAL until that independent check is improved.
        assert result["data_status"] == "PARTIAL"
        assert result["adaptive_route"]["strategy"] == "OFFICIAL_TITLE"
        assert result["answer_scope_gaps"] == ["năm xếp hạng di tích quốc gia"]
        assert result["knowledge_evidence"][0]["source_urls"] == row["sources"]
        decision = answer_frozen(query.replace("vào năm nào","theo quyết định nào"),[row])
        assert decision["data_status"] == "VERIFIED" and not decision["answer_scope_gaps"]
        wrong = answer_frozen(query.replace("1900","1901"),[row])
        assert wrong["data_status"] != "VERIFIED" and not wrong["knowledge_evidence"]
        row["provenance"][1]["source"] = "Không rõ cơ quan"
        unknown = answer_frozen(query,[row])
        assert unknown["data_status"] != "VERIFIED" and not unknown["knowledge_evidence"]


def test_explicit_independent_clauses_do_not_merge_two_places(answer_frozen):
    c1=CASES[3]
    c2=tuple(x.replace("Huế","Hội An").replace("dst:hue","dst:hoi-an") for x in c1)
    a,b=example_row(c1),example_row(c2)
    b["knowledge_id"]="mock:other-location"
    q=c1[0].rstrip("?")+"; "+c2[0]
    with offline():
        result=answer_frozen(q,[a,b])
        assert result["data_status"]=="VERIFIED"
        assert result["adaptive_route"]["strategy"]=="INDEPENDENT_CLAUSES"
        assert {e["entity_id"] for e in result["knowledge_evidence"]}=={"dst:hue","dst:hoi-an"}
        assert {s["entity_id"] for s in result["subjects"]}=={"dst:hue","dst:hoi-an"}
        partial=answer_frozen(q,[a])
        assert partial["data_status"]=="PARTIAL"
        assert [e["entity_id"] for e in partial["knowledge_evidence"]]==["dst:hue"]
        assert partial["answer_scope_gaps"]


def test_alternative_feature_uses_named_link_not_city_alias(answer_frozen):
    query = "Đặc điểm kiến trúc hoặc cảnh quan nổi bật của Hạ Long là gì?"
    row = example_row(("Giới thiệu về Vịnh Hạ Long",
                       "Vịnh Hạ Long có những trụ đá vôi nhô lên khỏi mặt biển.",
                       "overview", "DESTINATION", "rec:6b47a29bc2d37589f2b7", "Vịnh Hạ Long"))
    with offline():
        output = answer_frozen(query, [row])
        assert output["data_status"] == "PARTIAL"
        assert output["adaptive_route"]["strategy"] == "NAMED_FEATURE_ALTERNATIVE"
        assert row["value"] in output["answer"]
        assert "chưa đủ để khái quát" in output["answer"]
        ev, = output["knowledge_evidence"]
        assert ev["entity_id"] == row["entity_id"]
        assert ev["claim_revisions"] == [{"knowledge_id":row["knowledge_id"], "revision":row["revision"]}]
        for q in (query.replace(" hoặc cảnh quan", ""),
                  query.replace("hoặc", "và"), query.replace("Hạ Long", "Đà Nẵng"),
                  query.replace("?", " và giá vé hôm nay?"),
                  query.replace("Hạ Long", "Hạ Long và Hội An")):
            assert answer_frozen(q, [row]).get("adaptive_route",{}).get("strategy") != "NAMED_FEATURE_ALTERNATIVE"


def test_exact_structural_example_preserves_legacy_topic_and_scope(answer_frozen):
    query = "Đặc điểm kiến trúc hoặc cảnh quan nổi bật của Đà Nẵng là gì?"
    row = example_row(("Bảo tàng mẫu ở Đà Nẵng có đặc điểm kiến trúc nào?",
                       "Bảo tàng mẫu ở Đà Nẵng có mặt kính màu xanh.",
                       "topic:27","DESTINATION","dst:da-nang","Đà Nẵng"))
    with offline():
        result = answer_frozen(query, [row])
        assert result["data_status"] == "PARTIAL"
        assert result["adaptive_route"]["strategy"] == "NAMED_FEATURE_ALTERNATIVE"
        assert result["answer"].startswith("Ví dụ: ")
        assert "đối chiếu nguồn" not in result["answer"]
        assert result["knowledge_evidence"][0]["claim_key"] == "topic:27"
        assert result["knowledge_evidence"][0]["source_urls"] == row["sources"]
        for r in (dict(row, status="REVOKED"), dict(row, publication_authorized=False),
                  dict(row, entity="Hội An"), dict(row, related_entity_id="dst:hoi-an"),
                  dict(row, origin_candidate_ids=[]), dict(row, value="Bảo tàng mẫu ở Hội An có mặt kính màu xanh."),
                  dict(row, value="Bảo tàng mẫu ở Đà Nẵng phục vụ khách tham quan."),
                  dict(row, question="Địa điểm nào có mặt kính màu xanh?")):
            assert answer_frozen(query, [r]).get("adaptive_route",{}).get("strategy") != "NAMED_FEATURE_ALTERNATIVE"
        other = dict(row, knowledge_id="mock:competing", value=row["value"].replace("xanh","đỏ"))
        assert answer_frozen(query,[row,other]).get("adaptive_route",{}).get("strategy") != "NAMED_FEATURE_ALTERNATIVE"


def test_named_feature_selector_requires_revision_confirmation():
    from answer_recovery import reviewed_feature_example
    from knowledge_recognition import recognize
    q = "Kiến trúc/cảnh quan nổi bật ở Hạ Long là gì?"
    row = example_row(("Giới thiệu Vịnh Hạ Long","Vịnh Hạ Long nổi bật với các cột đá vôi.",
                       "overview","DESTINATION","rec:6b47a29bc2d37589f2b7","Vịnh Hạ Long"))
    assert reviewed_feature_example(q,recognize(q),[row],lambda *args: False) is None
    assert reviewed_feature_example(q,recognize(q),[row],lambda *args: True)["data_status"] == "PARTIAL"


@pytest.mark.parametrize("place,eid,title,fact", [
    ("Đà Nẵng", "dst:da-nang", "Ngư dân Nam Ô làm nghề nào?",
     "Người dân làng biển Nam Ô ở Đà Nẵng làm nghề đánh bắt hải sản."),
    ("Huế", "dst:hue", "Thợ tranh làng Sình thực hiện bước nào?",
     "Thợ tranh làng Sình ở Huế in nét trên giấy."),
    ("Hà Nội", "dst:ha-noi", "Hoa văn lụa Vạn Phúc nhìn như thế nào?",
     "Thợ dệt Vạn Phúc ở Hà Nội tạo các hoa văn chìm trên lụa."),
    ("Hội An", "dst:hoi-an", "Người trồng rau Trà Quế dùng vật liệu nào?",
     "Người trồng rau ở Trà Quế, Hội An dùng rong để bón cho rau."),
])
def test_explicit_community_alternative_is_partial(answer_frozen, place, eid, title, fact):
    query = "Những nhân vật hoặc cộng đồng quan trọng nào gắn với " + place + "?"
    row = example_row((title, fact, "topic:17", "PEOPLE", eid, place))
    with offline():
        result = answer_frozen(query, [row])
        assert result["data_status"] == "PARTIAL" and result["scope_incomplete"]
        assert fact in result["answer"] and result["answer_scope_gaps"]
        assert result["answer"].startswith("Ví dụ về cộng đồng địa phương: ")
        assert "đối chiếu nguồn" not in result["answer"]
        assert result["adaptive_route"]["strategy"] == "NAMED_COMMUNITY_ALTERNATIVE"
        ev, = result["knowledge_evidence"]
        assert ev["entity_id"] == eid and ev["source_urls"] == row["sources"]
        assert ev["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": 1}]


def test_community_selector_rejects_altered_scope_and_stale_revision(answer_frozen):
    from answer_recovery import reviewed_community_example
    from knowledge_recognition import recognize
    q = "Những nhân vật hoặc cộng đồng quan trọng nào gắn với Huế?"
    row = example_row(("Thợ tranh làng Sình thực hiện bước nào?",
                       "Thợ tranh làng Sình ở Huế in nét trên giấy.",
                       "topic:17", "PEOPLE", "dst:hue", "Huế"))
    assert reviewed_community_example(q, recognize(q), [row], lambda *a: False) is None
    mutations = [
        dict(row, status="REVOKED"), dict(row, publication_authorized=False),
        dict(row, domain="CULTURE"), dict(row, entity="Hội An"),
        dict(row, related_entity_id="dst:hoi-an"), dict(row, origin_candidate_ids=[]),
        dict(row, value="Thợ tranh làng Sình ở Hội An in nét trên giấy."),
        dict(row, value="Thợ tranh làng Sình in nét trên giấy. Huế có nhiều di tích."),
        dict(row, value="Ở Huế, người dân in nét trên giấy."),
        dict(row, question="Thợ tranh làng khác thực hiện bước nào?"),
        dict(row, question="Người Minh làm nghề gì?", value="Người Minh ở Huế làm nghề dệt."),
    ]
    for bad in mutations:
        assert reviewed_community_example(q, recognize(q), [bad], lambda *a: True) is None
    rival = dict(row, knowledge_id="mock:other", value=row["value"].replace("giấy", "vải"))
    assert reviewed_community_example(q, recognize(q), [row, rival], lambda *a: True) is None
    for bad in (q.replace("hoặc", "và"), q.replace(" hoặc cộng đồng", ""),
                q.replace("Huế", "Hội An"), q.replace("?", " và giá vé hôm nay?"),
                q.replace("Huế", "Huế và Hội An")):
        assert reviewed_community_example(bad, recognize(bad), [row], lambda *a: True) is None
    with offline():
        assert answer_frozen(q,[row]).get("adaptive_route",{}).get("strategy") == "NAMED_COMMUNITY_ALTERNATIVE"
