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


def test_champion_challenger_never_hides_regression():
    from qa.evolution_safety import compare_quality_receipts,digest
    baseline={"target_sha":SHA,"questions_evaluated":300,"passed":299,
        "quality_checks":[{"entity_name":"E","domain":"CULTURE","query":str(i),"ok":i>0}
                          for i in range(300)]}
    candidate={**baseline,"target_sha":"b"*40,"quality_checks":[dict(row)
               for row in baseline["quality_checks"]]}
    suite=digest(sorted(digest([row["entity_name"],row["domain"],row["query"]])
                        for row in baseline["quality_checks"]))
    candidate["quality_checks"][0]["ok"]=True
    candidate["quality_checks"][1]["ok"]=False
    result=compare_quality_receipts(SHA,"b"*40,baseline,candidate,expected_suite_sha256=suite)
    assert result["state"]=="HOLD_REGRESSION"
    assert len(result["improved_case_ids"])==len(result["regressed_case_ids"])==1
    candidate["quality_checks"][1]["ok"]=True
    candidate["passed"]=300
    result=compare_quality_receipts(SHA,"b"*40,baseline,candidate,expected_suite_sha256=suite)
    assert result["state"]=="IMPROVEMENT_REVIEW_REQUIRED"
    assert not result["release_authorized"] and not result["source_write_authorized"]
    assert not result["independent_runner_verified"] and not result["formal_acceptance"]
    assert result["quality_gaps_closed"]==0
    candidate["quality_checks"][1]["query"]="different"
    with pytest.raises(ValueError):
        compare_quality_receipts(SHA,"b"*40,baseline,candidate,expected_suite_sha256=suite)

def test_champion_challenger_rejects_stale_or_incomplete_report():
    from qa.evolution_safety import compare_quality_receipts,digest
    rows=[{"entity_name":"E","domain":"FOOD","query":str(i),"ok":True} for i in range(300)]
    baseline={"target_sha":SHA,"questions_evaluated":300,"passed":300,"quality_checks":rows}
    candidate={**baseline,"target_sha":"b"*40}
    suite=digest(sorted(digest(["E","FOOD",str(i)]) for i in range(300)))
    r=compare_quality_receipts(SHA,"b"*40,baseline,candidate,expected_suite_sha256=suite)
    assert r["state"]=="HOLD_NO_MEASURED_IMPROVEMENT"
    for bad in ({**candidate,"target_sha":SHA},{**candidate,"passed":299},
                {**candidate,"quality_checks":rows[:-1]},
                {**candidate,"quality_checks":rows[:-1]+[rows[0]]}):
        with pytest.raises(ValueError):
            compare_quality_receipts(SHA,"b"*40,baseline,bad,expected_suite_sha256=suite)
