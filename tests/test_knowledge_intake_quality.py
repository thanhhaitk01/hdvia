"""Review-only batch triage: no scoring, identity creation or publication."""
from copy import deepcopy
import json
import importlib
from datetime import datetime, timezone

import pytest
from test_site_event_detail import example_row

NOW=datetime(2026,12,29,tzinfo=timezone.utc)

def engine():
    spec=importlib.util.find_spec("qa.knowledge_intake_quality")
    assert spec is not None, "missing review-only intake quality engine"
    return importlib.import_module("qa.knowledge_intake_quality")

def candidate(i,question="Làng Mẫu ở Hội An có nghề thủ công nào?",content="Nghề dệt Mẫu.",**kw):
    payload=dict(status="CANDIDATE",review_only=True,manual_review_required=True,
                 publication_authorized=False,execution_authorized=False,
                 rights_status="PENDING_REVIEW",content=content,**kw)
    return dict(id=str(i),question=question,place="Hội An",domain="PEOPLE",
                status="CANDIDATE",payload_json=json.dumps(payload,ensure_ascii=False))

def run(rows,approved=(),gaps=()):
    return engine().audit_intake(rows,approved=approved,gaps=gaps,now=NOW)

def test_input_missing_source_is_not_knowledge_and_duplicates_do_not_disappear():
    a=candidate(1);b=candidate(2)
    c=candidate(3,content="Nghề gốm Mẫu.")
    out=run([c,b,a]);items={r["id"]:r for r in out["records"]}
    assert out["counts"]["total"]==3
    assert out["counts"]["missing_source"]==3
    assert items["1"]["exact_duplicate_group"]==items["2"]["exact_duplicate_group"]
    assert items["3"]["exact_duplicate_group"] is None
    assert all(r["same_question_variant"] for r in items.values())
    assert all(r["publication_authorized"] is False and r["execution_authorized"] is False for r in items.values())
    assert out["published"]==0 and out["score_effect"] is False
    assert run([a,b,c])==out

def test_minhash_proposals_never_merge_disagreeing_numbers():
    q="Người dân ở làng nghề Mẫu Hội An gìn giữ kỹ thuật dệt thủ công truyền thống như thế nào?"
    a=candidate(1,question=q)
    b=candidate(2,question=q.replace("như thế nào","ra sao"))
    c=candidate(3,question=q+" Năm 1901?")
    d=candidate(4,question=q+" Năm 1902?")
    out=run([a,b,c,d]);items={r["id"]:r for r in out["records"]}
    assert "2" in items["1"]["near_duplicate_ids"]
    assert "4" not in items["3"]["near_duplicate_ids"]
    assert all(r["exact_duplicate_group"] is None for r in items.values())
    assert out["counts"]["total"]==4

def test_reviewed_proof_requires_exact_identity_topic_claim_and_current_source():
    a=candidate(1,entity_id="dst:hoi-an",topic_id="topic:25")
    b=candidate(2,content="Nghề gốm Mẫu.",entity_id="dst:hoi-an",topic_id="topic:25")
    c=candidate(3)  # place label alone does not resolve the actual subject
    row=example_row((a["question"],"Nghề dệt Mẫu.","topic:25","PEOPLE","dst:hoi-an","Hội An"))
    out=run([a,b,c],[row]);items={r["id"]:r for r in out["records"]}
    assert items["1"]["lane"]=="RECONCILE_EXISTING"
    ref,=items["1"]["reviewed_refs"]
    assert ref["knowledge_id"]==row["knowledge_id"] and ref["revision"]==1
    assert ref["source_urls"]==row["sources"]
    assert items["2"]["lane"]=="REVIEW_CONFLICT"
    assert items["3"]["reviewed_refs"]==[]
    assert items["3"]["lane"]=="NEEDS_SOURCE"
    assert out["provenance"]["reviewed_claims"]==1
    # A newer revocation must not be revived by an older reviewed revision.
    revoked=dict(row,revision=2,status="REVOKED")
    assert run([a],[row,revoked])["records"][0]["reviewed_refs"]==[]
    for bad in (dict(row,publication_authorized=False),dict(row,rights_status="PENDING_REVIEW"),
                dict(row,provenance=[]),dict(row,conflicts=["unresolved"])):
        assert run([a],[bad])["records"][0]["reviewed_refs"]==[]

def test_source_urls_are_leads_not_evidence_and_priority_targets_known_gap():
    a=candidate(1,sources=["https://example.invalid/source"])
    b=candidate(2,question="Làng Khác có nghề gì?")
    b["place"]="Huế"
    gap={"query":a["question"],"domain":"PEOPLE","entity_name":"Hội An","ok":False}
    result=run([b,a],gaps=[gap]);first=result["records"][0]
    assert first["id"]=="1" and first["gap_priority"]=="EXACT_QUESTION"
    assert first["lane"]=="NEEDS_RIGHTS"
    assert first["reviewed_refs"]==[] and first["source_lead_count"]==1
    assert result["published"]==0

def test_malformed_policy_and_global_bounds_fail_closed():
    a=candidate(1);a["payload_json"]='{"content":"A","content":"B"}'
    b=candidate(2);p=json.loads(b["payload_json"]);p["publication_authorized"]=True;b["payload_json"]=json.dumps(p)
    result=run([a,b]);r={x["id"]:x for x in result["records"]}
    assert r["1"]["lane"]=="MALFORMED" and r["2"]["lane"]=="HOLD_POLICY"
    with pytest.raises(ValueError):run([candidate(1),candidate(1)])
    with pytest.raises(ValueError):run([candidate(i) for i in range(2001)])

def test_place_reference_is_only_a_hint_and_wrong_province_is_held():
    a=candidate(1,province_codes=["96"]);a["place"]="Tỉnh Cà Mau"
    b=candidate(2,province_codes=["48"]);b["place"]="Tỉnh Cà Mau"
    result=run([a,b]);r={x["id"]:x for x in result["records"]}
    assert r["1"]["place_reference_hint"]=="adm:96"
    assert r["1"]["reviewed_refs"]==[] and r["1"]["lane"]=="NEEDS_SOURCE"
    assert r["2"]["place_reference_hint"] is None
    assert "PLACE_CODE_CONFLICT" in r["2"]["reasons"]
    assert r["2"]["lane"]=="HOLD_IDENTITY_CONFLICT"

def test_conflicting_same_revision_never_becomes_provenance():
    a=candidate(1,entity_id="dst:hoi-an",topic_id="topic:25")
    row=example_row((a["question"],"Nghề dệt Mẫu.","topic:25","PEOPLE","dst:hoi-an","Hội An"))
    conflict=dict(row,value="Nghề khác.")
    for versions in ([row,conflict],[conflict,row]):
        with pytest.raises(ValueError):run([a],versions)

def test_literal_polarity_is_review_signal_not_verdict_on_raw_intake():
    a=candidate(1,content="Không phải là Nghề dệt Mẫu.",entity_id="dst:hoi-an",topic_id="topic:25")
    row=example_row((a["question"],"Nghề dệt Mẫu.","topic:25","PEOPLE","dst:hoi-an","Hội An"))
    r=run([a],[row])["records"][0]
    assert r["lane"]=="REVIEW_CONFLICT"
    assert r["evidence_relation"]=="POTENTIAL_LITERAL_CONTRADICTION"
    assert r["publication_authorized"] is False

def test_collection_manifest_not_record_evidence_and_pending_identity_not_canonical():
    a=candidate(1,entity_id="pending:mock:1",topic_id="topic:25",
                source_url="https://example.invalid/catalog/collection.json",
                publisher="Example",locator="Record 42",accessed_on="2026-12-27")
    b=candidate(2,entity_id="pending:mock:2",topic_id="topic:25",
                source_url="https://example.invalid/document",
                publisher="Example",locator="Section 2",accessed_on="2026-12-30")
    c=candidate(3,entity_id="pending:mock:3",topic_id="topic:25",
                source_url="https://example.invalid/document",
                publisher="Example",locator="Section 2",accessed_on="2026-12-27")
    r={x["id"]:x for x in run([a,b,c])["records"]}
    assert r["1"]["source_packet_state"]=="COLLECTION_METADATA_ONLY"
    assert r["2"]["source_packet_state"]=="METADATA_DATE_INVALID"
    assert r["3"]["source_packet_state"]=="LOCATOR_PRESENT_UNVERIFIED"
    assert all("PENDING_IDENTITY_NOT_CANONICAL" in x["reasons"] and not x["reviewed_refs"] for x in r.values())

def test_missing_facet_priority_is_more_precise_than_place_domain():
    a=candidate(1,question="Câu hỏi khác",entity_id="dst:hoi-an",topic_id="topic:25")
    b=candidate(2,question="Câu hỏi thứ hai",entity_id="pending:mock",topic_id="topic:25")
    c=candidate(3,question="Câu hỏi thứ ba",entity_id="pending:other",topic_id="topic:26")
    gap={"query":"Câu hỏi gốc","domain":"PEOPLE","entity_name":"Hội An","ok":False,
         "missing_scopes":[{"entity_id":"dst:hoi-an","topic_id":"topic:25","state":"REQUESTED_UNCONFIRMED"}]}
    out=run([a,b,c],gaps=[gap]);r={x["id"]:x for x in out["records"]}
    assert r["1"]["gap_priority"]=="EXACT_SCOPE_PROPOSAL"
    assert r["2"]["gap_priority"]=="PLACE_TOPIC_HINT"
    assert r["3"]["gap_priority"]=="PLACE_DOMAIN_ONLY"
    assert all(not x["publication_authorized"] for x in r.values())

def _observed_gap(*,present=False,scope=None,topic="topic:25",eid="dst:hoi-an",ok=False,
                  query="Giá trị văn hóa, phong tục và nghề truyền thống tại Hội An là gì?"):
    from qa.retrieval_diagnostics import scope_key
    return {"query":query,"domain":"PEOPLE","entity_name":"Hội An","ok":ok,
        "missing_scopes":[],"independent_audit":{"retrieval":{
            "availability":"OBSERVED","stage":"CANDIDATE_NOT_SHOWN" if present else "NO_CANDIDATE",
            "probes":[{"topic":topic,"scope_key":scope_key(eid,topic,scope),
                       "in_snapshot":present,"delivered":False,
                       **({"scope":scope} if scope else {})}]}}}

def test_observed_independent_gap_targets_exact_proposed_scope():
    a=candidate(1,question="Một câu hỏi khác",entity_id="dst:hoi-an",topic_id="topic:25")
    b=candidate(2,question="Một câu hỏi nữa",entity_id="pending:mock",topic_id="topic:25")
    c=candidate(3,question="Một chủ đề khác",entity_id="dst:hoi-an",topic_id="topic:26")
    x=run([c,b,a],gaps=[_observed_gap()]);r={v["id"]:v for v in x["records"]}
    assert r["1"]["gap_priority"]=="INDEPENDENT_SCOPE_PROPOSAL"
    assert r["2"]["gap_priority"]=="INDEPENDENT_PLACE_TOPIC_HINT"
    assert r["3"]["gap_priority"]=="PLACE_DOMAIN_ONLY"
    assert [v["id"] for v in x["records"]]==["1","2","3"]
    assert all(not v["publication_authorized"] and not v["execution_authorized"] for v in r.values())
    assert x["score_effect"] is False

def test_independent_gap_rejects_wrong_identity_conflict_and_reported_presence():
    a=candidate(1,question="Một câu hỏi khác",entity_id="dst:hoi-an",topic_id="topic:25")
    for gaps in ([_observed_gap(eid="dst:hue")],[_observed_gap(present=True)],
                 [_observed_gap(),_observed_gap(present=True)],[_observed_gap(ok=True)],
                 [_observed_gap(query="Nghề truyền thống tại Hội An và Huế là gì?")]):
        priority=run([a],gaps=gaps)["records"][0]["gap_priority"]
        assert priority not in {"INDEPENDENT_SCOPE_PROPOSAL","INDEPENDENT_PLACE_TOPIC_HINT"}

def test_independent_nearby_and_alternative_scope_not_generic_research():
    a=candidate(1,question="Một câu hỏi khác",entity_id="dst:hoi-an",topic_id="topic:01")
    b=candidate(2,question="Một câu hỏi khác",entity_id="dst:hoi-an",topic_id="topic:27")
    near=_observed_gap(scope="NEARBY_POI_RELATION",topic="topic:01")
    alt=_observed_gap(topic="topic:27")
    alt["independent_audit"]["retrieval"]["alternative_scope_hint"]="ARCHITECTURE_OR_LANDSCAPE_REVIEW"
    r=run([a,b],gaps=[near,alt])["records"]
    assert all(x["gap_priority"]=="PLACE_DOMAIN_ONLY" for x in r)

def test_independent_place_hint_does_not_override_different_canonical_identity():
    a=candidate(1,question="Câu hỏi về một địa danh khác",entity_id="dst:hue",topic_id="topic:25")
    x=run([a],gaps=[_observed_gap()])["records"][0]
    assert x["gap_priority"]=="PLACE_DOMAIN_ONLY"
    assert x["place_reference_hint"]=="dst:hoi-an"
    assert not x["publication_authorized"]
