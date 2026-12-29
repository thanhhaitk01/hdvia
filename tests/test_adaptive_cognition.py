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
