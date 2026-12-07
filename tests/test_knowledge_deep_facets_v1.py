"""Regression cases for the expanded taxonomy. No network or candidate publication."""
from knowledge_recognition import deep_facets, taxonomy
from knowledge_cognition import _facets, plan_query, synthesize
import knowledge_cognition as cognition

def test_parent_contract_and_source_routes():
    rows=deep_facets()
    assert len({r["id"] for r in rows})==len(rows)
    assert {r["parent_topic_id"] for r in rows}=={r["id"] for r in taxonomy()}
    assert all(r["source_ids"] for r in rows)

def test_deep_requests_and_parent_suppression():
    assert "topic:04/river_basin" in _facets("lưu vực sông")
    assert "topic:25/craft_origin" in _facets("lịch sử hình thành làng nghề")
    assert "topic:15/heroic_mothers" in _facets("bà mẹ Việt Nam anh hùng")
    assert "topic:29/rice_output" in _facets("sản lượng lúa")
    assert "topic:11/territorial_history" in _facets("lịch sử lãnh thổ")
    assert "topic:29/rice_output" in _facets("san luong lua")

def test_exact_facet_cannot_borrow_parent_data(monkeypatch):
    entity={"entity_id":"adm:48","name":"Đà Nẵng","entity_type":"PROVINCE","is_geographic":True,
            "catalog":{"agriculture":"Nội dung tổng quan không trả lời sản lượng lúa."}}
    monkeypatch.setattr(cognition,"_typed_index",lambda:(frozenset(),{}))
    recognition={"entities":[entity],"purpose":"LOOKUP","mention_spans":[]}
    plan=plan_query("sản lượng lúa",recognition,"LOOKUP")
    assert plan and len(plan["jobs"])==1 and plan["jobs"][0]["strict"]
    assert plan["jobs"][0]["facet"]=="topic:29/rice_output"
    result=synthesize(plan)
    assert result["data_status"]=="UNKNOWN"
    assert "Nội dung tổng quan" not in result["answer"]

def test_exclusion_and_two_facets(monkeypatch):
    entity={"entity_id":"adm:48","name":"Đà Nẵng","entity_type":"PROVINCE","is_geographic":True}
    monkeypatch.setattr(cognition,"_typed_index",lambda:(frozenset(),{}))
    recognition={"entities":[entity],"purpose":"LOOKUP","mention_spans":[]}
    plan=plan_query("sản lượng lúa và số trường phổ thông, không cần sản lượng thủy sản",recognition,"LOOKUP")
    assert plan
    assert {"topic:29/rice_output","topic:32/school_count"}<=set(plan["topics"])
    assert "topic:29/fishery_output" not in plan["topics"]


def test_deep_terms_do_not_invent_extra_general_history_requests():
    assert _facets("lịch sử lãnh thổ")==["topic:11/territorial_history"]
    assert _facets("lich su lanh tho")==["topic:11/territorial_history"]
    assert _facets("lịch sử hình thành làng nghề")==["topic:25/craft_origin"]
    result=_facets("lịch sử và lịch sử hình thành làng nghề")
    assert "topic:09" in result
    assert "topic:25/craft_origin" in result

def test_named_archaeological_culture_is_not_a_province(monkeypatch):
    from knowledge_recognition import recognize
    recognition=recognize("Văn hóa Hòa Bình")
    assert recognition["status"]=="RECOGNIZED"
    assert len(recognition["entities"])==1
    entity=recognition["entities"][0]
    assert entity["entity_id"]=="culture:hoa-binh"
    assert not entity["is_geographic"]
    monkeypatch.setattr(cognition,"_typed_index",lambda:(frozenset(),{}))
    plan=plan_query("Văn hóa Hòa Bình",recognition,"LOOKUP")
    assert plan and plan["topics"]==["topic:09/archaeological_cultures"]
    assert synthesize(plan)["data_status"]=="UNKNOWN"

def test_history_seed_recognition_only_and_existing_identity():
    from knowledge_recognition import recognize
    for query,eid in [("Nhà Nguyễn","dynasty:nha-nguyen"),
                      ("Triều Trần","dynasty:nha-tran"),
                      ("Văn hóa Sa Huỳnh","culture:sa-huynh"),
                      ("Phan Bội Châu","person:phan-boi-chau")]:
        result=recognize(query)
        assert any(e["entity_id"]==eid and not e["is_geographic"] for e in result["entities"])
        assert all(e["recognition_status"]!="VERIFIED" for e in result["entities"])


def test_named_subjects_keep_phrase_boundaries(monkeypatch):
    from knowledge_recognition import recognize
    q="Văn hóa Huế; ẩm thực Hội An"
    recognition=recognize(q)
    monkeypatch.setattr(cognition,"_typed_index",lambda:(frozenset(),{}))
    plan=plan_query(q,recognition,"HISTORY")
    assert plan is not None
    assert set(plan["topics"])=={"topic:18","topic:26"}
    assert plan["scope_mode"]=="CLAUSE"
    assert {(j["entity"]["name"],j["facet"]) for j in plan["jobs"]}=={("Huế","topic:18"),("Hội An","topic:26")}
    assert "topic:26/food_customs" not in _facets("văn hóa; ẩm thực")
    assert "topic:26/food_customs" in _facets("văn hóa ẩm thực")
