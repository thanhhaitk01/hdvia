"""Independent review to durable editorial hold integration, no live DB."""
from copy import deepcopy
from unittest.mock import Mock
import pytest
from qa.editorial_hold_queue import transfer_reviewed_holds,read_holds,hold_key
from qa.unified_review_feedback import REVIEW_KEY,digest
from qa.evolution_safety import retry_review

SHA="a"*40
TID="r:"+"b"*20

def fixture():
    identity={"task_id":TID,"entity_id":"adm:46","question":"Văn hóa Huế?","domain":"CULTURE"}
    exact={**identity,"completion_id":"rc:"+"c"*24,"record_id":"rcr:"+"d"*24,
        "next_action":"REVIEW_MISSING_EVIDENCE","review_only":True,
        "execution_authorized":False,"source_read_authorized":False,
        "publication_authorized":False,"quality_gap_closed":False}
    row={"task_id":TID,"completion_id":exact["completion_id"],"record_id":exact["record_id"],
        "receipt_sha256":digest(exact),"next_action":"REVIEW_MISSING_EVIDENCE",
        "state":"HOLD_RESEARCH_OR_EDITORIAL_REVIEW","actual_answer_retested":False,
        "quality_gap_closed":False,"publication_authorized":False,"execution_authorized":False,
        "source_read_authorized":False,"review_only":True,
        "editorial":{"editorial_action":"EXACT_EVIDENCE_REQUIRED",
            "reference_state":"NO_EXACT_REFERENCE_LOCATOR","identity_verified":False,
            "claim_verified":False,"source_access_granted":False,"publication_authorized":False}}
    prior={"target_sha":SHA,"learning_handoff":{"target_sha":SHA,
        "review_identities":[identity],"pending_reviews":[exact],"retained_child_receipts":[]}}
    review={"target_sha":SHA,"handoff_revision":1,"state":"INDEPENDENT_REVIEW_REQUIRED",
        "publication_authorized":False,"quality_gaps_closed":0,"rows":[row]}
    records={REVIEW_KEY:{"task_key":REVIEW_KEY,"revision":1,"payload":review}}
    class Store:
        def current(self,key): return deepcopy(records.get(key))
        def current_many(self,keys): return {k:self.current(k) for k in keys if k in records}
        def append(self,key,payload,expected_revision):
            if key in records: return "STALE_REVISION"
            assert expected_revision==0
            records[key]={"task_key":key,"revision":1,"payload":deepcopy(payload)}
            return "COMMITTED"
    completion=Mock()
    completion.pending_quality_review.return_value=exact
    return Store(),completion,prior,records

def test_archive_keeps_exact_recovery_request_and_no_authority():
    store,completion,prior,records=fixture()
    next_state,moved=transfer_reviewed_holds(store,completion,prior,sha=SHA,handoff_revision=1)
    assert moved==1 and next_state["learning_handoff"]["review_identities"]==[]
    assert prior["learning_handoff"]["review_identities"]
    held=read_holds(store,[TID],SHA)[TID]
    request=held["recovery_request"]
    assert request["task_id"]==TID and request["receipt_sha256"]==held["receipt_sha256"]
    assert request["request_kind"]=="PLAN_ALTERNATE_SOURCE_DISCOVERY"
    assert not request["execution_authorized"] and not request["source_read_authorized"]
    assert retry_review(request,[],100)["state"]=="HOLD_STOPPED"
    assert retry_review(request,[],100,stopped=False)["state"]=="RETRY_PROPOSAL_REVIEW_REQUIRED"
    # Replaying an identical transfer is idempotent.
    replay,count=transfer_reviewed_holds(store,completion,prior,sha=SHA,handoff_revision=1)
    assert replay==next_state and count==1
    records[hold_key(SHA,TID)]["payload"]["recovery_request"]["source_read_authorized"]=True
    with pytest.raises(ValueError): read_holds(store,[TID],SHA)

def test_stale_completion_is_not_archived():
    store,completion,prior,records=fixture()
    completion.pending_quality_review.return_value["record_id"]="rcr:"+"e"*24
    out,moved=transfer_reviewed_holds(store,completion,prior,sha=SHA,handoff_revision=1)
    assert moved==0 and out==prior and hold_key(SHA,TID) not in records

def test_stale_review_revision_does_not_transfer():
    store,completion,prior,records=fixture()
    out,moved=transfer_reviewed_holds(store,completion,prior,sha=SHA,handoff_revision=2)
    assert moved==0 and out==prior and hold_key(SHA,TID) not in records


def test_held_recovery_preflight_uses_exact_current_receipt(monkeypatch):
    from qa.recovery_preflight import prepare_held_recovery
    import source_registry
    store,completion,prior,records=fixture()
    transfer_reviewed_holds(store,completion,prior,sha=SHA,handoff_revision=1)
    holds=read_holds(store,[TID],SHA)
    rows=records[REVIEW_KEY]["payload"]["rows"]
    monkeypatch.setattr(source_registry,"source_keys_for",lambda domain:["wikidata","wikivoyage"])
    monkeypatch.setattr(source_registry,"free_reference_access",
                        lambda source:"FREE_REFERENCE_CANDIDATE" if source=="wikidata" else "HOLD_SOURCE_ACCESS_TERMS")
    report=prepare_held_recovery(holds,rows,completion,sha=SHA)
    row=report["rows"][0]
    assert row["state"]=="HOLD_TRUSTED_ATTEMPT_HISTORY_AND_LEASE_REQUIRED"
    assert row["source_candidates"]==["wikidata"]
    assert not row["source_read_authorized"] and not row["attempt_history_verified"]
    assert not row["independent_evidence_confirmed"] and report["executed_retries"]==0
    completion.pending_quality_review.return_value["record_id"]="rcr:"+"e"*24
    assert prepare_held_recovery(holds,rows,completion,sha=SHA)["rows"][0]["state"]=="HOLD_RECONCILE_CURRENT_COMPLETION"

def test_held_recovery_preflight_rejects_stale_review(monkeypatch):
    from qa.recovery_preflight import prepare_held_recovery
    store,completion,prior,records=fixture()
    transfer_reviewed_holds(store,completion,prior,sha=SHA,handoff_revision=1)
    holds=read_holds(store,[TID],SHA)
    rows=deepcopy(records[REVIEW_KEY]["payload"]["rows"])
    rows[0]["receipt_sha256"]="f"*64
    completion.reset_mock()
    result=prepare_held_recovery(holds,rows,completion,sha=SHA)
    assert result["rows"][0]["state"]=="HOLD_RECONCILE_CURRENT_REVIEW"
    completion.pending_quality_review.assert_not_called()
    assert not result["execution_authorized"]
