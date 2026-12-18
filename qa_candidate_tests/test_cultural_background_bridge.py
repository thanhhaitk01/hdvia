"""Legacy scoped evidence is retained without certifying missing subtopics."""
from copy import deepcopy
import conversation_engine as mod


def inputs():
    entity={"entity_id":"qa:a","name":"Điểm mẫu"}
    plan={"action":"LOOKUP","jobs":[{"entity":entity,"facet":f} for f in
        ("topic:18","topic:18/customs","topic:25")]}
    result={"answer":"Chưa đủ thông tin về phong tục và làng nghề.",
            "data_status":"UNKNOWN","confidence":"LOW","sources":[],
            "knowledge_evidence":[],"cognition":{"complete":False,"fulfilled":0,"total":3,
            "coverage":[{"entity_id":"qa:a","topic_id":j["facet"],"status":"MISSING",
                "fact_count":0,"conflict_count":0} for j in plan["jobs"]]}}
    return result,plan


def record(**kwargs):
    return {"entity_id":"qa:a","destination":"Điểm mẫu","domain":"CULTURE",
        "status":"VERIFIED","source_type":"curated_official_reference",
        "source":"QA fixture","summary":"Thông tin văn hóa đã có.",**kwargs}


def test_background_preserved_without_promoting_missing_facets(monkeypatch):
    result,plan=inputs()
    before=deepcopy(result["cognition"])
    monkeypatch.setattr(mod,"exact_place_claims",lambda *a,**k:[record()])
    monkeypatch.setattr(mod,"_published_source_urls",lambda r:["https://example.invalid/source"])
    out=mod._retain_cultural_background(result,plan)
    assert "Thông tin văn hóa đã có." in out["answer"]
    assert "Chưa đủ thông tin về phong tục và làng nghề." in out["answer"]
    assert out["data_status"]=="REFERENCE"
    assert out["cognition"]==before
    assert out["knowledge_evidence"][0]["claim_key"]=="topic:18"
    assert out["knowledge_evidence"][0]["status"]=="REFERENCE"
    assert out["knowledge_evidence"][0]["background_only"] is True


def test_wrong_scope_or_unreviewed_record_never_reused(monkeypatch):
    result,plan=inputs()
    before=deepcopy(result)
    monkeypatch.setattr(mod,"exact_place_claims",lambda *a,**k:[
        record(entity_id="qa:b"),record(status="CANDIDATE"),record(domain="FOOD"),
        record(entity_id=None,destination="Điểm khác"),record(valid_to="2020-01-01"),
        record(related_entity_id="qa:b"),record(publication_status="REVIEW_REQUIRED")])
    monkeypatch.setattr(mod,"_published_source_urls",lambda r:["https://example.invalid/source"])
    assert mod._retain_cultural_background(result,plan)==before


def test_period_and_conflict_keep_existing_hold(monkeypatch):
    result,plan=inputs()
    def forbidden(*a,**k):
        raise AssertionError("Do not retrieve background outside scope")
    monkeypatch.setattr(mod,"exact_place_claims",forbidden)
    assert mod._retain_cultural_background(result,dict(plan,year="1900"))==result
    result["cognition"]["coverage"][0]["status"]="CONFLICT"
    assert mod._retain_cultural_background(result,plan)==result
