import pytest
from qa.clean_foundation_ci import require_scope

def test_clean_ci_is_exact_branch_and_isolated():
    sha="a"*40
    env={"GITHUB_SHA":sha,"GITHUB_REF":"refs/heads/1.0",
         "GITHUB_EVENT_NAME":"push","GITHUB_ACTIONS":"true",
         "GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
         "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"file",
         "HDVIA_TASK_CHECKPOINT_BACKEND":"file",
         "HDVIA_QA_REPOSITORY_STOP":"1"}
    require_scope(env,sha)
    candidate = {**env, "GITHUB_REF": "refs/heads/codex/hdvia-1-0-operational-readiness"}
    require_scope(candidate, sha)
    for key, value in (("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_REPOSITORY", "fork/hdvia"),
                       ("GITHUB_SHA", "b" * 40), ("HDVIA_QA_REPOSITORY_STOP", "0")):
        with pytest.raises(RuntimeError):
            require_scope({**candidate, key: value}, sha)
    for key,value in (("HDVIA_QA_REPOSITORY_STOP","0"),
                      ("HDVIA_QA_REPOSITORY_STOP",""),
                      ("GITHUB_REF","refs/heads/main"),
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
         "HDVIA_TASK_CHECKPOINT_BACKEND":"file",
         "HDVIA_QA_REPOSITORY_STOP":"1"}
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


def test_component_observations_distinguish_missing_skipped_failure_and_pass(tmp_path):
    from qa.clean_foundation_ci import component_observations
    path=tmp_path/"fixture.xml"
    path.write_text("""<testsuites><testsuite>
      <testcase classname="test_foundation_handoff" name="test_actual_evaluation_handoff_is_held_and_does_not_store_raw_query"/>
      <testcase classname="tests.test_foundation_handoff" name="test_clean_checkout_research_plan_without_archived_receipts"><skipped/></testcase>
      <testcase classname="test_cognitive_control" name="test_hybrid_review_keeps_operational_dependencies_and_all_tasks"><failure/></testcase>
    </testsuite></testsuites>""",encoding="utf8")
    report=component_observations([path,tmp_path/"missing.xml"])
    p={r["id"]:r for r in report["processes"]}
    t={r["id"]:r for r in report["technology_groups"]}
    assert len(p)==28 and len(t)==10
    assert p["01"]["state"]=="COMPONENT_CHECK_PASSED"
    assert p["02"]["state"]=="COMPONENT_CHECK_INCOMPLETE"
    assert p["17"]["state"]=="NOT_OBSERVED"
    assert p["28"]["state"]=="NOT_OBSERVED"
    assert t["01"]["state"]=="COMPONENT_CHECK_FAILED"
    assert all(r["acceptance"]=="NOT_VERIFIED" for r in [*p.values(),*t.values()])
    assert not report["runtime_verified"] and not report["release_authorized"]


def test_handoff_and_ability_observations_do_not_turn_shared_case_into_acceptance(tmp_path):
    from qa.clean_foundation_ci import component_observations
    from hdvia_process_registry import BRAIN_HANDOFFS, ABILITY_GROUPS
    path=tmp_path/"fixture.xml"
    path.write_text("""<testsuites><testsuite>
      <testcase classname="tests.test_knowledge_ledger_postgres" name="test_shared_research_to_cognition_and_followup_recovery[clean]"/>
      <testcase classname="test_brain_connection_contracts" name="test_cns_keeps_distinct_resolver_identity_across_specialists"/>
      <testcase classname="test_foundation_handoff" name="test_empty_shared_topic_keeps_exact_scope_for_held_research"><failure/></testcase>
    </testsuite></testsuites>""",encoding="utf8")
    report=component_observations([path])
    edges={(r["from"],r["to"]):r for r in report["handoffs"]}
    assert set(edges)=={(a,b) for a,b,_ in BRAIN_HANDOFFS}
    assert edges["recognition","reasoning"]["state"]=="COMPONENT_CHECK_PASSED"
    assert edges["reasoning","research"]["state"]=="COMPONENT_CHECK_FAILED"
    assert edges["evaluation","research"]["state"]=="NOT_OBSERVED"
    assert edges["knowledge","synthesis"]["state"]=="COMPONENT_CHECK_PASSED"
    assert edges["evaluation","evolution"]["representative_case"]==edges["knowledge","synthesis"]["representative_case"]
    groups={row["name"]:row for row in report["ability_groups"]}
    assert set(groups)==set(ABILITY_GROUPS)
    for name,ids in ABILITY_GROUPS.items():
        row=groups[name]
        assert set(row["process_states"])==set(ids)
        assert row["process_count"]==len(ids)
        assert row["representative_process_checks_passed"]<=len(ids)
    assert all(r["acceptance"]=="NOT_VERIFIED" for r in [*edges.values(),*groups.values()])
    assert report["shared_handoff_checks_not_independent"] and not report["runtime_verified"]
    assert not report["release_authorized"]


@pytest.mark.parametrize("branch", ["1.0", "qa/issue-59-release-gate"])
def test_reviewed_manual_ci_requires_exact_sha_and_preserved_stop(branch):
    sha = "a" * 40
    env = {
        "GITHUB_SHA": sha, "GITHUB_REF": "refs/heads/" + branch,
        "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "thanhhaitk01/hdvia",
        "HDVIA_QA_EXPECTED_SHA": sha, "HDVIA_QA_REPOSITORY_STOP": "1",
        "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "file",
        "HDVIA_TASK_CHECKPOINT_BACKEND": "file",
    }
    require_scope(env, sha)
    for key, value in (
        ("GITHUB_REF", "refs/heads/main"), ("GITHUB_REF", "refs/tags/1.0"),
        ("GITHUB_REPOSITORY", "fork/hdvia"), ("HDVIA_QA_EXPECTED_SHA", ""),
        ("HDVIA_QA_EXPECTED_SHA", "b"*40), ("HDVIA_QA_REPOSITORY_STOP", ""),
        ("HDVIA_QA_REPOSITORY_STOP", "0"), ("DATABASE_URL", "not-a-real-url"),
    ):
        with pytest.raises(RuntimeError):
            require_scope({**env, key: value}, sha)
