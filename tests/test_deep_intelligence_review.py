import copy
import json
from unittest.mock import Mock, patch

import pytest

from cognitive_control import attach, model_review
from cognitive_evidence_bridge import typed_review
from knowledge_gap_engine import KnowledgeGapEngine


def result():
    return {"query":"Lịch sử Huế", "answer":"Nội dung minh họa có nguồn đã ghi nhận.",
            "domain":"HISTORY","data_status":"VERIFIED","confidence":"HIGH",
            "places":[{"entity_id":"poi:1","name":"Huế"}],
            "sources":["HDVIA Verified Knowledge Warehouse"],
            "cognition":{"action":"LOOKUP","total":1,"fulfilled":1,"complete":True,
                         "coverage":[{"entity_id":"poi:1","topic_id":"topic:09","status":"AVAILABLE",
                                      "conflict_count":0,"unconfirmed_fact_count":0,"fact_count":1}]},
            "knowledge_evidence":[{"entity_id":"poi:1","subject":"Huế","claim_key":"topic:09",
                  "status":"VERIFIED","fact":"Nội dung minh họa.","source":"HDVIA Verified Knowledge Warehouse",
                  "claim_ids":["claim:1"],"source_urls":["https://example.org/reviewed"]}]}


def inspect(r, primary="HISTORY", places=None, intents=None):
    original=copy.deepcopy(r)
    audit=attach({},r["query"],primary,intents or [],r["places"] if places is None else places,r)["cognitive_control"]
    assert r==original
    assert audit["verified_truth"] is False
    assert audit["quality_review"]["score"] is None
    return audit


def test_precise_typed_scope_reaches_existing_cognitive_control():
    a=inspect(result())
    assert a["status"]=="COVERAGE_PRESENT"
    assert a["coverage_present"]==["history"]
    assert a["coverage_unknown"]==[]
    q=a["quality_review"]
    assert sum(c["weight"] for c in q["criteria"])==100
    assert q["next_action"]=="INDEPENDENT_QUALITY_REVIEW"
    assert q["publication_authorized"] is False
    assert q["source_linked_fact_count"]==1


@pytest.mark.parametrize("status",["CANDIDATE","REFERENCE","REVOKED",None])
def test_non_verified_typed_claim_never_satisfies_scope(status):
    r=result(); r["knowledge_evidence"][0]["status"]=status
    a=inspect(r)
    assert a["typed_review"]["status"]=="NEEDS_REVIEW"
    assert a["coverage_unknown"]==["history"]
    assert a["quality_review"]["next_action"]=="RETRIEVE_MISSING_EVIDENCE"
    assert KnowledgeGapEngine().from_record(r)


@pytest.mark.parametrize("url",["https://", "https://user@example.org/a", "https://example.org/a b", "http://example.org/a"])
def test_bad_source_link_never_counts(url):
    r=result();r["knowledge_evidence"][0]["source_urls"]=[url]
    a=inspect(r)
    assert a["typed_review"]["traceable_count"]==0
    assert a["quality_review"]["source_linked_fact_count"]==0


@pytest.mark.parametrize("field,value",[("unconfirmed_fact_count",1),("fact_count",3),("fact_count",True),("conflict_count",-1)])
def test_malformed_or_incomplete_scope_counts_are_held(field,value):
    r=result();r["cognition"]["coverage"][0][field]=value
    assert typed_review(r)["status"]=="NEEDS_REVIEW"
    assert inspect(r)["status"]=="NEEDS_REVIEW"


def test_wrong_entity_not_rescued_by_same_name():
    r=result();r["knowledge_evidence"][0]["entity_id"]="poi:2"
    assert inspect(r)["coverage_unknown"]==["history"]


def test_unrequested_domain_not_used_to_fill_missing_facet():
    r=result();a=inspect(r,primary="FOOD")
    assert a["coverage_unknown"]==["food"]
    assert a["quality_review"]["next_action"]=="RETRIEVE_MISSING_EVIDENCE"


def test_conflicts_prioritized_over_further_retrieval():
    r=result();r["cognition"]["coverage"][0]["conflict_count"]=1
    assert inspect(r)["quality_review"]["next_action"]=="RESOLVE_CONFLICT"


def test_multiple_subjects_must_all_be_covered():
    r=result();r["places"].append({"name":"Hội An","entity_id":"poi:2"})
    assert inspect(r)["coverage_unknown"]==["history"]


def test_non_geographical_subject_is_not_missing():
    r=result();r["subjects"]=r["places"];r["places"]=[]
    a=inspect(r,places=r["subjects"])
    assert a["missing_subject_count"]==0 and a["coverage_unknown"]==[]


def test_exact_topic_gap_reaches_existing_learning_engine():
    r=result(); assert not KnowledgeGapEngine().from_record(r)
    r["knowledge_evidence"]=[]
    gaps=KnowledgeGapEngine().from_record(r)
    assert len(gaps)==1 and "MISSING_REQUESTED_SCOPE" in gaps[0]["reason"]
    assert "MISSING_REQUESTED_SCOPE" in gaps[0]["reason"]


def test_reference_status_not_upgraded_by_evidence():
    r=result();r["data_status"]="REFERENCE"
    a=inspect(r)
    assert a["status"]=="NEEDS_REVIEW"
    assert a["quality_review"]["next_action"]=="RETRIEVE_MISSING_EVIDENCE"


def test_model_advice_remains_bounded_metadata():
    r=result();r["knowledge_evidence"]=[]
    gateway=Mock();gateway.ask_cognitive.return_value={"ok":True,"attempted":True,"text":'{"order":["history"],"clarify":false,"fact":"fabricated"}'}
    env={"VERCEL_ENV":"preview","HDVIA_COGNITIVE_PREVIEW":"1","HDVIA_COGNITIVE_BUDGET_APPROVED":"1","HDVIA_COGNITIVE_PROVIDER":"gemini"}
    with patch.dict("os.environ",env,clear=True):
        a=attach({},r["query"],"HISTORY",[],r["places"],r,gateway=gateway)["cognitive_control"]
    assert a["model_review"]["status"]=="REJECTED"
    assert a["provider_calls"]==1
    sent=json.loads(gateway.ask_cognitive.call_args.args[0]); assert set(sent)=={"missing_dimensions","missing_subject_count","explicit_gap"}
    assert "Huế" not in str(sent)
    assert a["quality_review"]["publication_authorized"] is False
