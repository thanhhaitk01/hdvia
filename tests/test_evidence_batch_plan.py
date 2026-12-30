from copy import deepcopy
from datetime import date
import pytest

from qa.evidence_batch_plan import plan_batch

DAY=date(2026,12,29)

def check(q, stage, domain="HISTORY", ok=False):
    return {"entity_name":"Hội An","domain":domain,"query":q,"ok":ok,
            "independent_audit":{"retrieval":{"stage":stage}}}

def row(**kw):
    return dict({"candidate_id":"a","entity":"Hội An","entity_id":"dst:hoi-an",
                 "topic_id":"topic:09","question":"Lịch sử?","value":"Một đề xuất.",
                 "status":"CANDIDATE","review_only":True,"rights_status":"PENDING_REVIEW",
                 "publication_authorized":False,"execution_authorized":False,"import_authorized":False,
                 "source_url":"https://example.org/article","publisher":"example.org",
                 "locator":"Section 1","accessed_on":"2026-12-29"},**kw)

def packet(*rows):
    return {"review_only":True,"publication_authorized":False,"execution_authorized":False,
            "import_authorized":False,"candidates":list(rows)}

def run(b,a,p=None,approved=None):
    return plan_batch(b,a,p if p is not None else packet(),approved or [],as_of=DAY)

def test_partition_covers_all_observations_without_promoting_or_mutating():
    b=[check("a","NO_CANDIDATE"),check("b","OPERATIONAL","WEATHER"),
       check("c","MEDIA","MEDIA"),check("d","CANDIDATE_NOT_SHOWN"),
       check("e","UNKNOWN"),check("f","TRACE_FOUND",ok=True)]
    a=deepcopy(b);a[0]["ok"]=True;a[5]["ok"]=False
    p=packet(row());snapshot=deepcopy((b,a,p))
    out=run(b,a,p)
    assert out["total_cases"]==sum(out["lanes"].values())==6
    assert out["observed_before_pass"]==out["observed_after_pass"]==1
    assert out["transitions"]=={"FAIL_TO_PASS":1,"FAIL_TO_FAIL":4,"PASS_TO_FAIL":1}
    assert out["lanes"]=={"OBSERVED_PASS":1,"LIVE_RECEIPT_REQUIRED":1,"MEDIA_RECEIPT_REQUIRED":1,
                          "RETRIEVAL_SCOPE_REVIEW":1,"UNCLASSIFIED_HOLD":1,"ANSWER_CONTRACT_REVIEW":1}
    assert out["after_hypothetical"] and not out["release_evidence"]
    assert not any(out[k] for k in ("publication_authorized","execution_authorized","import_authorized","score_effect"))
    assert (b,a,p)==snapshot

def test_rejects_changed_or_duplicate_questions_and_non_boolean_observation():
    a=[check("a","NO_CANDIDATE")]
    for b in ([check("b","NO_CANDIDATE")],a+a,[dict(a[0],ok=1)]):
        with pytest.raises(ValueError):run(b,a)
    # Reordered rows still match exact question identities.
    b=a+[check("b","NO_CANDIDATE")]
    assert run(b,b[::-1])["total_cases"]==2

def test_packet_keeps_conflicts_and_wrong_scope_out_of_ready_queue():
    cases=[check("a","NO_CANDIDATE")]
    rows=[row(),row(candidate_id="b",entity_id="adm:51"),
          row(candidate_id="c",topic_id="topic:14",source_url="https://example.org/collection.json"),
          row(candidate_id="d",topic_id="topic:40",accessed_on="2027-01-01"),
          row(candidate_id="e",topic_id="topic:18",publication_authorized=True),
          row(candidate_id="f",entity="Quảng Ngãi",entity_id="rec:447e8be38c9a259a1644")]
    result=run(cases,cases,packet(*rows),[row()])["candidate_review"]
    issues={r["candidate_id"]:r["issues"] for r in result["records"]}
    assert "OCCUPIED_OR_DUPLICATE_SCOPE" in issues["a"]
    assert "IDENTITY_RECONCILIATION_REQUIRED" in issues["b"]
    assert "SOURCE_PACKET_INCOMPLETE" in issues["c"]
    assert "SOURCE_DATE_INVALID" in issues["d"]
    assert "NOT_REVIEW_ONLY" in issues["e"]
    assert "IDENTITY_RECONCILIATION_REQUIRED" in issues["f"]
    assert result["counts"]=={"SCOPE_REVIEW_HOLD":6}

def test_even_complete_locator_needs_curator_and_rights_review():
    cases=[check("a","NO_CANDIDATE")]
    result=run(cases,cases,packet(row()))["candidate_review"]["records"][0]
    assert result["state"]=="CURATOR_AND_RIGHTS_REVIEW_REQUIRED"
    assert not result["publication_authorized"]

def test_duplicate_packet_refuses_ambiguous_candidate_id_and_executable_packet():
    cases=[check("a","NO_CANDIDATE")]
    for p in (packet(row(),row()),dict(packet(row()),import_authorized=True)):
        with pytest.raises(ValueError):run(cases,cases,p)
