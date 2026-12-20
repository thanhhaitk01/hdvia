"""Exact requested facets control coarse audit coverage; background is context."""
from copy import deepcopy
from cognitive_control import attach, plan, review
from cognitive_evidence_bridge import typed_review


def fixture():
    entity={"name":"Điểm mẫu","entity_id":"qa:a"}
    evidence={"entity_id":"qa:a","subject":"Điểm mẫu","claim_key":"topic:18",
              "status":"VERIFIED","source":"HDVIA Verified Knowledge Warehouse",
              "fact":"Thông tin văn hóa mẫu.","claim_ids":["qa:culture"],
              "source_urls":["https://example.invalid/fixture"]}
    return {"answer":"Thông tin văn hóa mẫu.", "places":[entity], "subjects":[entity],
            "data_status":"PARTIAL","knowledge_evidence":[evidence,
                {"subject":"Điểm mẫu","claim_key":"CULTURE","status":"VERIFIED",
                 "source":"catalog","fact":"Thông tin nền mẫu."}],
            "cognition":{"action":"LOOKUP","total":2,"fulfilled":1,"complete":False,
                "coverage":[{"entity_id":"qa:a","topic_id":"topic:18","status":"AVAILABLE","fact_count":1},
                            {"entity_id":"qa:a","topic_id":"topic:25","status":"MISSING","fact_count":0}]}}


def test_missing_craft_overrides_broad_culture_coverage():
    result=fixture()
    before=deepcopy(result)
    audit=attach({},"Văn hóa và nghề truyền thống","CULTURE",[],result["places"],result)["cognitive_control"]
    assert audit["status"]=="NEEDS_REVIEW"
    assert "culture" not in audit["coverage_present"]
    assert "culture" in audit["coverage_unknown"]
    assert audit["problem_structure"]["decision_state"]=="HOLD_FOR_EVIDENCE_REVIEW"
    assert "culture" in audit["problem_structure"]["review_order"]
    assert result==before


def test_background_never_counts_even_if_mislabeled_verified():
    result=fixture()
    result["knowledge_evidence"][0]["regional_context_only"]=True
    result["knowledge_evidence"][1]["background_only"]=True
    assert typed_review(result)["matrix"][0]["state"]=="SOURCE_UNCONFIRMED"
    assert review(plan("Văn hóa","CULTURE",[],result["places"]),result)["coverage_unknown"]==["culture"]
    audit=attach({},"Văn hóa","CULTURE",[],result["places"],result)["cognitive_control"]
    assert audit["quality_review"]["source_linked_fact_count"]==0


def test_both_exact_facets_preserve_traceable_scope():
    result=fixture()
    result["knowledge_evidence"]=[result["knowledge_evidence"][0],
        {**result["knowledge_evidence"][0],"claim_key":"topic:25","claim_ids":["qa:craft"]}]
    result["cognition"]["coverage"][1].update(status="AVAILABLE",fact_count=1)
    result["cognition"].update(complete=True,fulfilled=2)
    result["data_status"]="VERIFIED"
    audit=attach({},"Văn hóa và nghề truyền thống","CULTURE",[],result["places"],result)["cognitive_control"]
    assert audit["typed_review"]["status"]=="TRACEABLE_SCOPE"
    assert audit["coverage_present"]==["culture"]
    assert audit["coverage_unknown"]==[]
    assert audit["verified_truth"] is False
