import pytest
from qa.clean_foundation_ci import require_scope

def test_clean_ci_is_exact_branch_and_isolated():
    sha="a"*40
    env={"GITHUB_SHA":sha,"GITHUB_REF":"refs/heads/1.0",
         "GITHUB_EVENT_NAME":"push","GITHUB_ACTIONS":"true",
         "GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
         "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"file",
         "HDVIA_TASK_CHECKPOINT_BACKEND":"file"}
    require_scope(env,sha)
    for key,value in (("GITHUB_REF","refs/heads/main"),
                      ("GITHUB_REF","refs/heads/qa/issue-59-release-gate"),
                      ("GITHUB_SHA","b"*40),("GITHUB_EVENT_NAME","workflow_dispatch"),
                      ("VERCEL_ENV","production"),("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres"),
                      ("DATABASE_URL","fixture"),("HDVIA_QA_KNOWLEDGE_DATABASE_URL","fixture")):
        with pytest.raises(RuntimeError):
            require_scope({**env,key:value},sha)


def test_exact_technical_receipt_never_grants_data_or_runtime_acceptance():
    from qa.clean_foundation_ci import technical_receipt,TECHNICAL_STEPS
    sha="a"*40
    env={"GITHUB_SHA":sha,"GITHUB_REF":"refs/heads/1.0",
         "GITHUB_EVENT_NAME":"push","GITHUB_ACTIONS":"true",
         "GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
         "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"file",
         "HDVIA_TASK_CHECKPOINT_BACKEND":"file"}
    report={"release":"1.0.0","bundle_sha256":"b"*64,
            "technology_groups":10,"brain_capabilities":8,"support_departments":5,
            "ability_groups":12,"processes":28,"handoff_contracts":11,
            "installed_versions_checked":True,"retired_operational_state_absent":True,
            "runtime_verified":False,"release_authorized":False}
    outcomes=dict.fromkeys(TECHNICAL_STEPS,"success")
    def result(**kwargs):
        return technical_receipt(env,sha,**{
            "baseline_bundle":"b"*64,"report":report,"outcomes":outcomes,**kwargs})
    receipt=result()
    assert receipt["technical_state"]=="TECHNICAL_CHECKS_PASSED"
    assert len(receipt["processes"])==28 and len(receipt["handoffs"])==11
    assert len(receipt["ability_groups"])==12
    assert len(receipt["technology_groups"])==10
    assert all(not g["integration_authorized"] and not g["data_acquisition_authorized"]
               and g["acceptance"]=="NOT_VERIFIED" for g in receipt["technology_groups"])
    assert all(p["runtime_state"]=="NOT_OBSERVED" for p in receipt["processes"])
    for key in ("data_acquisition_authorized","publication_authorized","production_write",
                "deployment_authorized","runtime_verified","release_authorized"):
        assert receipt[key] is False
    assert receipt["formal_acceptance"]=="NOT_VERIFIED"
    assert result(baseline_bundle="c"*64)["technical_state"]=="HOLD_TECHNICAL_CHECKS"
    for step in TECHNICAL_STEPS:
        assert result(outcomes={**outcomes,step:"failure"})["technical_state"]=="HOLD_TECHNICAL_CHECKS"
        assert result(outcomes={**outcomes,step:"skipped"})["technical_state"]=="HOLD_TECHNICAL_CHECKS"
    with pytest.raises(ValueError,match="Invalid technical step"):
        result(outcomes={**outcomes,"research_sync":"unknown"})
    with pytest.raises(ValueError,match="Invalid foundation version"):
        result(report={**report,"release_authorized":True})
