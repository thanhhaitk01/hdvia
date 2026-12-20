"""Exact administrative context cannot fill a destination's missing facet."""
from copy import deepcopy
import conversation_engine as mod
import knowledge_cognition as cognition


def inputs(**overrides):
    entity={"entity_id":"qa:destination","name":"Đà Nẵng","entity_type":"DESTINATION",
            "is_geographic":True,"recognition_status":"CATALOG",
            "admin_unit":"Thành phố Đà Nẵng",**overrides}
    plan={"action":"LOOKUP","jobs":[{"entity":entity,"facet":"topic:25"}]}
    result={"answer":"Chưa đủ thông tin về nghề truyền thống.","data_status":"UNKNOWN",
            "confidence":"LOW","knowledge_evidence":[],"sources":[],
            "cognition":{"complete":False,"fulfilled":0,"total":1,"coverage":[{
                "entity_id":"qa:destination","topic_id":"topic:25","status":"MISSING",
                "conflict_count":0,"fact_count":0}]}}
    return result,plan


def test_exact_public_regional_context_is_not_destination_evidence(monkeypatch):
    result,plan=inputs()
    coverage=deepcopy(result["cognition"])
    def regional(p):
        assert p["jobs"][0]["strict"] is True
        assert p["jobs"][0]["entity"]["entity_id"]=="adm:48"
        assert p["topics"]==["topic:25"]
        return {"cognition":{"coverage":[{"entity_id":"adm:48","topic_id":"topic:25","status":"AVAILABLE"}]},
                "knowledge_evidence":[{"entity_id":"adm:48","subject":"Thành phố Đà Nẵng",
                    "claim_key":"topic:25","fact":"Dữ kiện cấp thành phố mẫu.",
                    "source":"HDVIA Verified Knowledge Warehouse","claim_ids":["qa:regional"],
                    "source_urls":["https://example.invalid/fixture"],"status":"VERIFIED"}]}
    monkeypatch.setattr(cognition,"synthesize",regional)
    out=mod._retain_regional_culture_context(result,plan)
    assert "Bối cảnh tham khảo ở phạm vi Thành phố Đà Nẵng" in out["answer"]
    assert "Chưa đủ thông tin" in out["answer"]
    assert out["knowledge_evidence"][0]["entity_id"]=="adm:48"
    assert out["knowledge_evidence"][0]["status"]=="REFERENCE"
    assert out["knowledge_evidence"][0]["regional_context_only"] is True
    assert out["cognition"]==coverage


def test_different_place_or_unresolved_period_never_borrows_context(monkeypatch):
    def forbidden(*a,**k):
        raise AssertionError("No out-of-scope regional lookup")
    monkeypatch.setattr(cognition,"synthesize",forbidden)
    for overrides in ({"name":"Hội An"},{"entity_type":"LANDMARK"},
                      {"admin_unit":"Quảng Nam"},{"parent_destination":"Đà Nẵng"}):
        result,plan=inputs(**overrides)
        assert mod._retain_regional_culture_context(result,plan)==result
    result,plan=inputs()
    assert mod._retain_regional_culture_context(result,dict(plan,year="1900"))==result


def test_conflicting_regional_data_not_rendered(monkeypatch):
    result,plan=inputs()
    before=deepcopy(result)
    monkeypatch.setattr(cognition,"synthesize",lambda p:{"cognition":{"coverage":[
        {"entity_id":"adm:48","topic_id":"topic:25","status":"CONFLICT","conflict_count":1}]},
        "knowledge_evidence":[]})
    assert mod._retain_regional_culture_context(result,plan)==before
