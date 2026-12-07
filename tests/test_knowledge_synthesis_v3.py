import json
from pathlib import Path
import pytest
from conversation_engine import ConversationIntelligenceEngine
import knowledge_cognition as cognition
from knowledge_recognition import taxonomy

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for key in ("HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH","HDVIA_AI_AUTO_ENRICH"): monkeypatch.setenv(key,"0")

def row(value,slot=None,year=None,**kw):
    return {"entity_id":"dst:hue","topic_id":"topic:09","status":"VERIFIED","sources":["https://example.invalid/qa"],"provenance":[{"source":"QA"}],"value":value,"claim_slot":slot,"event_year":year,**kw}

def test_locked_contract_ids_are_preserved():
    lock=json.loads((ROOT/"data/beta3_contract_lock.json").read_text())
    seed=json.loads((ROOT/"data/warehouse/typed_knowledge_seed_v3.json").read_text())["records"]
    assert set(lock["topic_ids"])<={t["id"] for t in taxonomy()}
    assert {(r["knowledge_id"],r["entity_id"],r["topic_id"]) for r in lock["seed_claim_identities"]}<={(r["knowledge_id"],r["entity_id"],r["topic_id"]) for r in seed}
    assert lock["release_ready"] is False
    for group in lock["groups"]:
        assert all((ROOT/p).is_file() for p in group["gates"])

def test_complementary_atomic_facts_ordered_and_provenance_retained(monkeypatch):
    a=row("Sự kiện QA thứ nhất","first_event",1802,knowledge_id="qa:1")
    b=row("Sự kiện QA thứ hai","second_event",1945,knowledge_id="qa:2")
    monkeypatch.setattr(cognition,"load_typed_claims",lambda:[b,a,{**a,"knowledge_id":"qa:3"}])
    r=ConversationIntelligenceEngine().answer("Lịch sử Huế")
    assert r["data_status"]=="VERIFIED"
    assert r["answer"].index("1802")<r["answer"].index("1945")
    assert r["answer"].count("Sự kiện QA thứ nhất")==1
    assert r["cognition"]["synthesis"]["facts"]==2
    assert set(r["knowledge_evidence"][0]["claim_ids"])=={"qa:1","qa:3"}
    assert r["knowledge_evidence"][0]["source_urls"]==["https://example.invalid/qa"]

def test_one_conflicting_slot_does_not_erase_independent_fact(monkeypatch):
    monkeypatch.setattr(cognition,"load_typed_claims",lambda:[row("Dữ kiện QA A","first"),row("Dữ kiện QA B","first"),row("Dữ kiện độc lập QA","second")])
    r=ConversationIntelligenceEngine().answer("Lịch sử Huế")
    assert r["data_status"]=="PARTIAL"
    assert r["cognition"]["coverage"][0]["status"]=="PARTIAL_CONFLICT"
    assert r["cognition"]["fulfilled"]==0 and not r["cognition"]["complete"]
    assert "Dữ kiện độc lập QA" in r["answer"] and "Dữ kiện QA A" not in r["answer"] and "Dữ kiện QA B" not in r["answer"]

def test_unkeyed_and_keyed_unreconciled_claims_fail_closed(monkeypatch):
    monkeypatch.setattr(cognition,"load_typed_claims",lambda:[row("Nội dung QA chưa phân rã"),row("Nội dung QA đã phân rã","event")])
    r=ConversationIntelligenceEngine().answer("Lịch sử Huế")
    assert r["data_status"]=="UNKNOWN" and r["cognition"]["coverage"][0]["status"]=="CONFLICT"

def test_arbitrary_claim_slots_cannot_bypass_count_conflicts(monkeypatch):
    base={"entity_id":"dst:hue","topic_id":"topic:31/population_total","as_of":"2025","scope":"QA","status":"VERIFIED","sources":["QA"],"provenance":[{"source":"QA"}]}
    monkeypatch.setattr(cognition,"load_typed_claims",lambda:[{**base,"value":123,"claim_slot":"a"},{**base,"value":456,"claim_slot":"b"}])
    r=ConversationIntelligenceEngine().answer("Dân số Huế năm 2025 là bao nhiêu?")
    assert r["data_status"]=="UNKNOWN" and r["cognition"]["coverage"][0]["status"]=="CONFLICT"

def test_comparison_is_topic_aligned_and_missing_side_explicit(monkeypatch):
    r=ConversationIntelligenceEngine().answer("So sánh lịch sử và kinh tế Huế và Hội An")
    assert r["cognition"]["synthesis"]["layout"]=="TOPIC"
    assert r["answer"].index("Lịch sử:")<r["answer"].index("Kinh tế:")
    assert "Chưa đủ dữ liệu để đối chiếu" in r["answer"]
    assert r["data_status"]=="PARTIAL"

def test_multiple_facets_attach_to_right_subject():
    r=ConversationIntelligenceEngine().answer("Lịch sử và văn hóa Huế và ẩm thực Hội An")
    assert r["cognition"]["scope_mode"]=="CLAUSE"
    assert {(x["subject"],x["topic_id"]) for x in r["cognition"]["coverage"]}=={("Huế","topic:09"),("Huế","topic:18"),("Hội An","topic:26")}

def test_shared_scope_still_applies_all_topics():
    r=ConversationIntelligenceEngine().answer("Lịch sử và ẩm thực Huế và Hội An")
    assert r["cognition"]["scope_mode"]=="SHARED"
    assert r["cognition"]["total"]==4

def test_same_text_across_facets_shown_once_without_losing_coverage(monkeypatch):
    a=row("Dữ kiện QA giống nhau","one")
    b={**a,"topic_id":"topic:18","claim_slot":"two"}
    monkeypatch.setattr(cognition,"load_typed_claims",lambda:[a,b])
    r=ConversationIntelligenceEngine().answer("Lịch sử và văn hóa Huế")
    assert r["answer"].count("Dữ kiện QA giống nhau")==1
    assert r["cognition"]["fulfilled"]==2 and r["cognition"]["synthesis"]["facts"]==2


def test_pair_links_use_exact_existing_reviewed_claim():
    from knowledge_recognition import recognize
    q="Mối liên hệ giữa Nguyễn Du và nhà Nguyễn"
    plan=cognition.plan_query(q,recognize(q),"HISTORY")
    assert plan and plan["action"]=="RELATION"
    result=cognition.synthesize(plan)
    assert result["data_status"]=="PARTIAL"
    assert "đi sứ dưới triều Nguyễn" in result["answer"]
    assert result["knowledge_evidence"][0]["related_entity_id"]=="dynasty:nha-nguyen"
    assert not result["cognition"]["complete"]

def test_pair_links_never_infer_from_cooccurrence_or_candidate(monkeypatch):
    from knowledge_recognition import recognize
    q="Mối liên hệ giữa Nguyễn Du và nhà Nguyễn"
    plan=cognition.plan_query(q,recognize(q),"HISTORY")
    assert plan
    fake={"entity_id":"person:nguyen-du","topic_id":"topic:15","knowledge_id":"qa:link",
          "status":"VERIFIED","value":"Nguyễn Du và nhà Nguyễn","sources":["https://example.invalid/qa"],
          "provenance":[{"source":"QA","url":"https://example.invalid/qa","locator":"QA"}]}
    link={"target_entity_id":"dynasty:nha-nguyen","relation_type":"HISTORICAL_ASSOCIATION",
          "excerpt":fake["value"],"review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}
    monkeypatch.setattr(cognition,"load_typed_claims",lambda:[fake,{**fake,"status":"CANDIDATE_REVIEW","relation_links":[link]}])
    assert cognition.synthesize(plan)["data_status"]=="UNKNOWN"
    monkeypatch.setattr(cognition,"load_typed_claims",lambda:[{**fake,"relation_links":[{**link,"excerpt":"Không có trong hồ sơ"}]}])
    assert cognition.synthesize(plan)["data_status"]=="UNKNOWN"

def test_pair_relation_only_accepts_direct_matching_ids():
    from knowledge_synthesis import reviewed_pair_links
    row={"entity_id":"person:a","topic_id":"topic:15","knowledge_id":"qa:a","status":"VERIFIED",
         "value":"QA","sources":["https://example.invalid/qa"],
         "provenance":[{"source":"QA","url":"https://example.invalid/qa","locator":"QA"}],
         "relation_links":[{"target_entity_id":"person:b","relation_type":"HISTORICAL_ASSOCIATION",
                            "excerpt":"QA","review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}]}
    assert reviewed_pair_links([row],"person:a","person:c")==([],0)
    assert len(reviewed_pair_links([row],"person:b","person:a")[0])==1
    assert reviewed_pair_links([row],"person:a","person:b","1802")==([],0)


def test_approved_population_comparison_requires_common_measurement_scope():
    from knowledge_synthesis import compare_approved_population
    facet="topic:31/population_total"
    jobs=[{"entity":{"entity_id":eid,"name":name,"entity_type":"PROVINCE"},"facet":facet}
          for eid,name in [("qa:a","Tỉnh QA A"),("qa:b","Tỉnh QA B")]]
    base={"topic_id":facet,"status":"VERIFIED","human_approved":True,
          "as_of":"2025","scope":"QA cùng phương pháp","comparison_scope_id":"qa:2025",
          "unit":"person","sources":["https://example.invalid/qa"],
          "provenance":[{"source":"QA","url":"https://example.invalid/qa","locator":"QA"}]}
    a={**base,"entity_id":"qa:a","knowledge_id":"qa:1","value":120000}
    b={**base,"entity_id":"qa:b","knowledge_id":"qa:2","value":90000}
    def compare(x,y):
        return compare_approved_population(jobs,{("qa:a",facet):x,("qa:b",facet):y},
                                           "2025",cognition._typed_value)
    assert compare([a],[b])["state"]=="COMPARABLE"
    assert "30.000" in compare([a],[b])["text"]
    assert compare([a],[{**b,"human_approved":False}])["state"]=="REVIEW_REQUIRED"
    assert compare([a],[{**b,"comparison_scope_id":"qa:other"}])["state"]=="NOT_COMPARABLE"
    assert compare([a],[{**b,"as_of":"2024"}])["state"]=="INSUFFICIENT_EVIDENCE"
    assert compare([a,{**a,"value":130000}],[b])["state"]=="CONFLICT"
    assert compare([a],[])["state"]=="INSUFFICIENT_EVIDENCE"

def test_population_compare_cannot_certify_unapproved_candidates(monkeypatch):
    facet="topic:31/population_total"
    jobs=[{"entity":{"entity_id":eid,"name":name,"entity_type":"PROVINCE"},"facet":facet,
           "label":"Dân số","strict":True}
          for eid,name in [("qa:a","Tỉnh QA A"),("qa:b","Tỉnh QA B")]]
    base={"topic_id":facet,"status":"VERIFIED","value":120000,"as_of":"2025",
          "scope":"QA","sources":["https://example.invalid/qa"],"provenance":[{"source":"QA"}]}
    monkeypatch.setattr(cognition,"load_typed_claims",lambda:[
        {**base,"entity_id":"qa:a"},{**base,"entity_id":"qa:b","value":90000}])
    plan={"action":"COMPARE","jobs":jobs,"topics":[facet],"year":"2025",
          "scope_mode":"SHARED","duration_minutes":None}
    result=cognition.synthesize(plan)
    assert result["data_status"]=="PARTIAL"
    assert result["cognition"]["synthesis"]["comparison_state"]=="REVIEW_REQUIRED"
    assert not result["cognition"]["complete"]
    assert "Chưa đủ căn cứ" in result["answer"]


def test_explanation_pilot_reuses_exact_existing_claim():
    from knowledge_recognition import recognize
    q="Phố cổ Hội An: phân tích nguyên nhân bảo tồn cấu trúc đô thị"
    plan=cognition.plan_query(q,recognize(q),"HISTORY")
    assert plan and plan["action"]=="EXPLAIN"
    result=cognition.synthesize(plan)
    assert result["data_status"]=="PARTIAL"
    assert "góp phần giữ lại cấu trúc phố cổ" in result["answer"]
    assert not result["cognition"]["complete"]

def test_explanation_annotations_do_not_infer_unrelated_cause(monkeypatch):
    from knowledge_recognition import recognize
    q="Phố cổ Hội An: phân tích nguyên nhân phát triển kinh tế"
    plan=cognition.plan_query(q,recognize(q),"HISTORY")
    assert plan and plan["action"]=="EXPLAIN"
    assert cognition.synthesize(plan)["data_status"]=="UNKNOWN"

def test_explanation_rejects_unreviewed_or_conflicting_claims():
    from knowledge_synthesis import collect_explanation
    key="phan tich nguyen nhan bao ton cau truc do thi"
    note={"aspect":"CAUSE","target_key":"qa","request_keys":[key],"excerpt":"QA",
          "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}
    row={"entity_id":"qa:a","topic_id":"topic:09","knowledge_id":"qa:1","status":"VERIFIED",
         "value":"QA","sources":["https://example.invalid/qa"],
         "provenance":[{"source":"QA","url":"https://example.invalid/qa","locator":"QA"}],
         "explanation_annotations":[note]}
    assert len(collect_explanation([row],"qa:a",key)[0])==1
    assert collect_explanation([{**row,"status":"CANDIDATE_REVIEW"}],"qa:a",key)==([],0)
    assert collect_explanation([row],"qa:b",key)==([],0)
    assert collect_explanation([row],"qa:a","phan tich nguyen nhan khac")==([],0)
    assert collect_explanation([row,{**row,"value":"QA khác","explanation_annotations":[{**note,"excerpt":"QA khác"}]}],"qa:a",key)==([],1)
