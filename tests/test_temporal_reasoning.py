"""A time chain joins only explicit reviewed events of the same named site."""
from test_reviewed_answer_scopes import answer_frozen
from test_site_event_detail import example_row
from selfqa_feedback_loop import offline

SITE = "Bảo tàng Mẫu Huế"
TITLE = "Bảo tàng Mẫu ở Huế"
TWO = f"Vì sao lịch sử {SITE} có cả mốc 1901 lẫn 1905?"
YEARS = f"{SITE} khởi công và khánh thành vào năm nào?"
DIFF = f"Từ năm khởi công đến năm khánh thành {SITE} cách nhau bao nhiêu năm?"
REASON = f"Vì sao {SITE} được mở rộng vào giữa thập niên 1930?"
START = f"{TITLE} khởi công xây dựng năm 1901."
OPEN = f"{TITLE} khánh thành năm 1905."
CAUSE = f"Giữa thập niên 1930, {TITLE} mở rộng để có thêm chỗ trưng bày hiện vật."


def row(question, value, key):
    r = example_row((question, value, "topic:12", "HISTORY", "dst:hue", "Huế"))
    r["knowledge_id"] = "mock:" + key
    return r


def test_two_event_chain_across_independently_reviewed_revisions(answer_frozen):
    a = row(f"{SITE} khởi công năm nào?", START, "start")
    b = row(f"{SITE} khánh thành năm nào?", OPEN, "open")
    with offline():
        for q in (TWO, YEARS, DIFF):
            result = answer_frozen(q,[a,b])
            # Independent detail checker remains conservative on a site
            # qualifier and "khởi công xây dựng". Do not relax it here.
            assert result["data_status"] == ("PARTIAL" if q==YEARS else "VERIFIED")
            assert result["temporal_reasoning"]["events"] == [
                {"role":"START","year":1901},{"role":"OPEN","year":1905}]
            assert result["temporal_reasoning"]["calendar_year_difference"] == 4
            assert {e["claim_ids"][0] for e in result["knowledge_evidence"]} == {"mock:start","mock:open"}
            assert result["temporal_reasoning"]["inferred_cause"] is False
            assert "1901" in result["answer"] and "1905" in result["answer"]
        only_start = answer_frozen(TWO,[a])
        assert only_start["data_status"] == "PARTIAL"
        assert len(only_start["knowledge_evidence"]) == 1
        assert only_start.get("answer_scope_gaps")


def test_explicit_expansion_reason_does_not_infer_from_time_sequence(answer_frozen):
    a = row(TWO,START.removesuffix(".")+" và khánh thành năm 1905. "+CAUSE,"combined")
    with offline():
        result=answer_frozen(REASON,[a])
        assert result["data_status"] == "VERIFIED"
        assert "có thêm chỗ trưng bày hiện vật" in result["answer"]
        assert len(result["knowledge_evidence"])==1
        assert result["knowledge_evidence"][0]["claim_revisions"]==[{"knowledge_id":"mock:combined","revision":1}]
        negative=answer_frozen(REASON,[dict(a,value=START+" "+OPEN)])
        assert negative["data_status"]!="VERIFIED" and not negative["knowledge_evidence"]
        wrong_period=answer_frozen(REASON.replace("1930","1940"),[a])
        assert not wrong_period["knowledge_evidence"]
        conflicted=row(REASON,CAUSE.replace("có thêm chỗ trưng bày hiện vật","sửa khu vực sinh hoạt"),"other-reason")
        assert not answer_frozen(REASON,[a,conflicted])["knowledge_evidence"]


def test_temporal_reasoning_never_joins_wrong_site_or_conflicting_years(answer_frozen):
    a=row(f"{SITE} khởi công năm nào?",START,"start")
    b=row(f"{SITE} khánh thành năm nào?",OPEN,"open")
    disputed=row(f"{SITE} khánh thành năm nào?",OPEN,"disputed")
    disputed["provenance"][0]["conflicts"]=["unresolved date"]
    variants=[
        [a,disputed],
        [a,dict(b,value=OPEN.replace("Mẫu","Khác"))],
        [a,dict(b,value=OPEN.replace("1905","1899"))],
        [a,b,row(f"{SITE} khánh thành năm nào?",OPEN.replace("1905","1906"),"conflict")],
        [a,b,row(f"{SITE} khánh thành năm nào?",f"{TITLE} không khánh thành năm 1905.", "negated")],
        [a,b,row(f"{SITE} khánh thành năm nào?",f"{TITLE} khánh thành năm 1906; tài liệu mâu thuẫn.", "unparsed")],
        [a,dict(b,publication_authorized=False)],
        [a,dict(b,entity_id="dst:hoi-an")],
    ]
    with offline():
        for records in variants:
            for order in (records,list(reversed(records))):
                result=answer_frozen(TWO,order)
                assert result["data_status"]!="VERIFIED"
                assert not result.get("temporal_reasoning",{}).get("calendar_year_difference")
        for query in (TWO.replace("Mẫu","Khác"),TWO+" Giá vé hôm nay?",TWO.replace("1905","1906")):
            result=answer_frozen(query,[a,b])
            assert result["data_status"]!="VERIFIED"
            assert not result.get("temporal_reasoning",{}).get("calendar_year_difference")
