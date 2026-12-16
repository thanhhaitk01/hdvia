"""Secret-free contract tests for 27/28. No external requests."""
import pytest
from qa.evolution_safety import proposal_request,static_review,recovery_key,retry_review

SHA="a"*40
def proposal():
    return proposal_request(SHA,"evolution:"+"b"*64,"ANSWER_EXECUTION_REPAIR")

def request():
    r={"target_sha":SHA,"task_id":"r:"+"c"*20,"completion_id":"rc:"+"c"*24,
       "record_id":"rcr:"+"c"*24,"receipt_sha256":"c"*64,
       "request_kind":"PLAN_ALTERNATE_SOURCE_DISCOVERY","state":"HOLD_TRUSTED_EXECUTOR_REVIEW",
       "max_tasks":1,"execution_authorized":False,"source_read_authorized":False,
       "publication_authorized":False,"quality_gap_closed":False}
    return {**r,"recovery_key":recovery_key(r)}

def test_static_proposal_only():
    p=proposal()
    r=static_review(p,"conversation_engine.py","def f(): return 1","def f(): return 2")
    assert r["state"]=="STATIC_REVIEW_ONLY_INDEPENDENT_TEST_REQUIRED"
    assert not r["security_verified"] and not r["execution_authorized"]
    assert not r["source_write_authorized"] and not r["release_authorized"]
    assert r["before_sha256"]!=r["after_sha256"]

def test_new_capability_is_held():
    r=static_review(proposal(),"conversation_engine.py","x=1","import os\nos.system('x')")
    assert r["state"]=="HOLD_NEW_CAPABILITY_REVIEW"
    assert r["new_imports"]==["os"] and r["new_sensitive_call_names"]==["system"]

@pytest.mark.parametrize("path,after",[(".github/workflows/x.yml","x=2"),("../conversation_engine.py","x=2"),
    ("conversation_engine.py","x=("),("conversation_engine.py","x=1")])
def test_outside_scope_or_invalid(path,after):
    with pytest.raises(ValueError): static_review(proposal(),path,"x=1",after)

def test_tampered_proposal():
    with pytest.raises(ValueError):
        static_review({**proposal(),"source_write_authorized":True},"conversation_engine.py","x=1","x=2")

def receipt(r,n,t,outcome="NO_EVIDENCE"):
    return {"recovery_key":r["recovery_key"],"attempt":n,"finished_at":t,"outcome":outcome}

def test_retry_and_cooldown():
    r=request()
    assert retry_review(r,[],100)["state"]=="HOLD_STOPPED"
    assert retry_review(r,[],100,stopped=False)["state"]=="RETRY_PROPOSAL_REVIEW_REQUIRED"
    prior=[receipt(r,1,100)]
    assert retry_review(r,prior,399,stopped=False)["state"]=="HOLD_COOLDOWN"
    x=retry_review(r,prior,400,stopped=False)
    assert x["state"]=="RETRY_PROPOSAL_REVIEW_REQUIRED"
    assert not x["execution_authorized"] and not x["source_read_authorized"]
    assert retry_review(r,prior+[receipt(r,2,400),receipt(r,3,1000)],2200,stopped=False)["state"]=="HOLD_RETRY_BUDGET_EXHAUSTED"

def test_ready_and_stale_receipts():
    r=request()
    assert retry_review(r,[receipt(r,1,100,"RECEIPT_READY")],100,stopped=False)["state"]=="HOLD_INDEPENDENT_RECEIPT_REVIEW"
    with pytest.raises(ValueError): retry_review({**r,"record_id":"rcr:"+"d"*24},[],100)
    with pytest.raises(ValueError): retry_review(r,[receipt(r,2,100)],100)
    with pytest.raises(ValueError): retry_review(r,[receipt(r,1,100,"RECEIPT_READY"),receipt(r,2,200)],200)

def test_recovery_identity_and_grants():
    r=request()
    assert recovery_key(r)==r["recovery_key"]
    for change in ({"execution_authorized":True},{"max_tasks":True},{"receipt_sha256":"bad"}):
        with pytest.raises(ValueError): recovery_key({**r,**change})
