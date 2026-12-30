import unittest
from hdvia_evolution_control import plan, extension_inventory, capability_review

SHA = "a" * 40


class EvolutionControlTests(unittest.TestCase):
    def test_extension_inventory(self):
        self.assertEqual([x["id"] for x in extension_inventory()], ["27", "28"])
        self.assertEqual(plan(SHA)["inventory_total"], 28)

    def test_success_does_not_authorize_release(self):
        report = plan(SHA, self_qa="success", integrity="success",
                      threshold="success", regression="success", learning="success")
        self.assertEqual(report["actions"], [])
        self.assertEqual(report["formal_acceptance"], "LOCKED")
        self.assertFalse(report["release_authorized"])
        self.assertFalse(report["production_write"])
        self.assertFalse(report["schema_change_authorized"])
        self.assertFalse(report["role_change_authorized"])
        self.assertEqual(report["external_ai_calls"], 0)
        self.assertTrue(report["project_180"]["state"].startswith("LOCKED"))

    def test_learning_failure_preserves_output(self):
        r = plan(SHA, learning="failure")
        action = next(x for x in r["actions"] if x["check"] == "learning")
        self.assertEqual(action["action"], "PRESERVE_AND_REVIEW_LEARNING_OUTPUT")
        self.assertFalse(action["automatic_production_write"])

    def test_failed_qa_proposes_not_applies_patch(self):
        r = plan(SHA, integrity="failure")
        self.assertEqual(next(x for x in r["actions"] if x["check"] == "integrity")["action"],
                         "DIAGNOSE_AND_PROPOSE_TESTED_PATCH")
        self.assertFalse(r["production_write"])

    def test_unknown_and_skipped_are_not_pass(self):
        r = plan(SHA, self_qa="skipped", regression="cancelled")
        self.assertEqual(len(r["actions"]), 5)
        self.assertTrue(all(x["action"] == "COLLECT_MISSING_EVIDENCE" for x in r["actions"]))

    def test_all_groups_and_processes_covered_without_inferred_success(self):
        r = plan(SHA, self_qa="success", integrity="success",
                 threshold="success", regression="success", learning="success")["capability_review"]
        self.assertEqual(len(r["groups"]), 12)
        self.assertEqual(len(r["processes"]), 28)
        self.assertEqual({i for g in r["groups"] for i in g["process_ids"]},
                         {f"{i:02d}" for i in range(1, 29)})
        self.assertTrue(all(p["reported_outcome"] == "unknown" for p in r["processes"]))

    def test_exact_process_failure_prioritized_without_granting_acceptance(self):
        r = capability_review(SHA, {
            "28": {"sha": SHA, "outcome": "failure", "evidence_id": "ci:recovery"},
            "03": {"sha": SHA, "outcome": "success", "evidence_id": "ci:verification"},
        })
        self.assertEqual(r["processes"][0]["id"], "28")
        self.assertEqual(r["processes"][-1]["id"], "03")
        self.assertEqual(r["processes"][-1]["acceptance"], "NOT_VERIFIED")
        self.assertFalse(r["release_authorized"])

    def test_reject_stale_and_invalid_evidence(self):
        for evidence in (
            {"29": None},
            {"01": {"sha": "b"*40, "outcome": "success", "evidence_id": "ci:1"}},
            {"01": {"sha": SHA, "outcome": True, "evidence_id": "ci:1"}},
            {"01": {"sha": SHA, "outcome": "success", "evidence_id": ""}},
        ):
            with self.assertRaises(ValueError):
                capability_review(SHA, evidence)

    def test_reject_bad_inputs(self):
        for sha in ("main", "", "x" * 40, None):
            with self.assertRaises(ValueError):
                plan(sha)
        for status in ("PASS", True, None, []):
            with self.assertRaises(ValueError):
                plan(SHA, integrity=status)


if __name__ == "__main__":
    unittest.main()


class ActualFeedbackTests(unittest.TestCase):
    def fixture(self):
        cases=[{"entity_name":"Huế","domain":"HISTORY","query":"Câu "+str(i),"ok":i>0,
                "repair_routes":["RETRIEVAL_RUNTIME_REPAIR"] if i==0 else [],
                "editorial":{"flags":[]}} for i in range(300)]
        failure={"entity_name":"Huế","expected_domain":"HISTORY","query":"Câu 0"}
        from qa.score_policy import RUBRIC_VERSION
        return {"target_sha":SHA,"review_version":RUBRIC_VERSION,
                "questions_evaluated":300,"passed":299,"quality_checks":cases,
                "failures":[failure]}

    def test_feedback_assigns_runtime_and_editorial_without_score_change(self):
        from hdvia_evolution_control import quality_feedback_plan
        data=self.fixture()
        data["quality_checks"][1]["editorial"]["flags"]=["REVIEW_EXACT_REPETITION"]
        result=quality_feedback_plan(SHA,data)
        self.assertEqual(result["passed"],299)
        self.assertEqual(result["unresolved"],1)
        self.assertEqual([t["process_id"] for t in result["tasks"]],["28","27"])
        self.assertFalse(result["project_180_authorized"])
        self.assertTrue(all(not t["execution_authorized"] for t in result["tasks"]))
        self.assertEqual(result["score_delta"],0)
        self.assertEqual(result,quality_feedback_plan(SHA,data))

    def test_reject_stale_incomplete_and_unrecognized_routes(self):
        from hdvia_evolution_control import quality_feedback_plan
        for change in ("stale","missing","route","outcome","obsolete"):
            data=self.fixture()
            if change=="stale": data["target_sha"]="b"*40
            elif change=="obsolete": data.pop("review_version")
            elif change=="missing": data["quality_checks"].pop()
            elif change=="route": data["quality_checks"][0]["repair_routes"]=["RUN_ARBITRARY_CODE"]
            else: data["quality_checks"][0]["ok"]=True
            with self.assertRaises(ValueError): quality_feedback_plan(SHA,data)

    def test_durable_review_recovery_does_not_grant_execution(self):
        from hdvia_evolution_control import preview_recovery_plan
        row={"task_id":"task:1","state":"HOLD_LEDGER_CHANGED_DURING_RETEST",
             "quality_gap_closed":False,"publication_authorized":False,"execution_authorized":False,
             "source_read_authorized":False,"review_only":True}
        result=preview_recovery_plan(SHA,[row])
        self.assertEqual(result["tasks"][0]["process_id"],"28")
        self.assertFalse(result["tasks"][0]["execution_authorized"])
        self.assertEqual(result["score_delta"],0)
        with self.assertRaises(ValueError):
            preview_recovery_plan(SHA,[{**row,"execution_authorized":True}])

    def test_missing_evidence_routes_exact_receipt_to_recovery(self):
        from hdvia_evolution_control import preview_recovery_plan
        base={"state":"HOLD_RESEARCH_OR_EDITORIAL_REVIEW",
              "next_action":"REVIEW_MISSING_EVIDENCE","review_only":True,
              "quality_gap_closed":False,"publication_authorized":False,
              "execution_authorized":False,"source_read_authorized":False,
              "actual_answer_retested":False,
              "editorial":{"editorial_action":"EXACT_EVIDENCE_REQUIRED",
                  "reference_state":"NO_EXACT_REFERENCE_LOCATOR",
                  "claim_verified":False,"identity_verified":False,
                  "source_access_granted":False,"publication_authorized":False}}
        rows=[dict(base,task_id="r:"+x*20,completion_id="rc:"+x*24,
                   record_id="rcr:"+x*24,receipt_sha256=x*64) for x in ("a","b")]
        result=preview_recovery_plan(SHA,rows)
        self.assertEqual(len(result["tasks"]),2)
        for row,task in zip(rows,result["tasks"]):
            self.assertEqual(task["process_id"],"28")
            self.assertEqual(task["next_action"],"PLAN_ALTERNATE_SOURCE_DISCOVERY")
            req=task["recovery_request"]
            self.assertEqual(req["target_sha"],SHA)
            self.assertEqual(req["receipt_sha256"],row["receipt_sha256"])
            self.assertEqual(req["completion_id"],row["completion_id"])
            self.assertEqual(req["required_processes"],["02","03","04","10","28"])
            self.assertEqual(req["state"],"HOLD_TRUSTED_EXECUTOR_REVIEW")
            self.assertFalse(any(req[k] for k in ("execution_authorized",
                "source_read_authorized","publication_authorized","quality_gap_closed")))
        self.assertEqual(result,preview_recovery_plan(SHA,rows))
        self.assertEqual(result["score_delta"],0)
        invalid=dict(rows[0],receipt_sha256="bad")
        task=preview_recovery_plan(SHA,[invalid])["tasks"][0]
        self.assertEqual(task["next_action"],"RECONCILE_CURRENT_CHECKPOINT_BEFORE_RETRY")
        self.assertNotIn("recovery_request",task)
        for reference,action in (
            ("EXACT_REFERENCE_METADATA_CONFIRMED_NOT_VERIFIED","PLAN_SCOPED_EVIDENCE_VERIFICATION"),
            ("HOLD_MISSING_DURABLE_REFERENCE","RECONCILE_CURRENT_CHECKPOINT_BEFORE_RETRY"),
            ("EXACT_REFERENCE_LOOKUP_REQUIRED","RECONCILE_REFERENCE_BEFORE_RETRY")):
            row=dict(rows[0],editorial=dict(base["editorial"],reference_state=reference))
            self.assertEqual(preview_recovery_plan(SHA,[row])["tasks"][0]["next_action"],action)


def test_request_improvement_review_rejects_unknown_actions_and_positive_grants():
    import pytest
    from hdvia_evolution_control import request_improvement_review
    audit={"metacognition":{"state":"EDITORIAL_GAP","truth_verified":False,
                           "execution_authorized":False,"publication_authorized":False},
           "quality_review":{"review_actions":["REVIEW_GUIDE_DELIVERY"],
                             "verified_truth":False,"publication_authorized":False}}
    result=request_improvement_review(audit)
    assert [t["route"] for t in result["tasks"]]==["EDITORIAL_QUALITY_REVIEW"]
    assert result==request_improvement_review(audit)
    with pytest.raises(ValueError):
        request_improvement_review({**audit,"quality_review":{
            **audit["quality_review"],"review_actions":["UNRECOGNIZED_ACTION"]}})
    with pytest.raises(ValueError):
        request_improvement_review({**audit,"metacognition":{
            **audit["metacognition"],"execution_authorized":True}})


def test_traceable_answer_review_binds_revision_without_accepting_quality():
    import pytest
    from hdvia_evolution_control import preview_recovery_plan
    row={"task_id":"r:"+"a"*20,"completion_id":"rc:"+"a"*24,
         "record_id":"rcr:"+"a"*24,"receipt_sha256":"b"*64,
         "answer_sha256":"c"*64,"knowledge_id":"qa:claim","revision":1,
         "state":"TRACEABLE_ACTUAL_ANSWER_EDITORIAL_REVIEW_REQUIRED",
         "actual_answer_retested":True,"exact_revision_delivered":True,
         "revision_unchanged":True,"contract_pass":True,"scope_review":"TRACEABLE_SCOPE",
         "review_only":True,"quality_gap_closed":False,"execution_authorized":False,
         "source_read_authorized":False,"publication_authorized":False}
    result=preview_recovery_plan(SHA,[row])
    task=result["tasks"][0]
    assert task["process_id"]=="27"
    target=task["review_target"]
    assert target["target_sha"]==SHA and target["revision"]==1
    assert target["receipt_sha256"]==row["receipt_sha256"]
    assert target["answer_sha256"]==row["answer_sha256"]
    assert target["route"]=="EDITORIAL_QUALITY_REVIEW"
    assert not target["quality_gap_closed"] and not target["execution_authorized"]
    assert result["score_delta"]==0 and not result["release_authorized"]
    for k,v in (("revision_unchanged",False),("exact_revision_delivered",False),
                ("contract_pass",False),("revision",True),("answer_sha256","bad"),
                ("scope_review","STALE_SNAPSHOT"),("completion_id","")):
        rejected=preview_recovery_plan(SHA,[{**row,k:v}])["tasks"][0]
        assert rejected["process_id"]=="28"
        assert "review_target" not in rejected
    stale=preview_recovery_plan(SHA,[{**row,"state":"HOLD_CURRENT_REVISION_MISMATCH",
                                         "actual_answer_retested":False}])["tasks"][0]
    assert stale["process_id"]=="28" and "review_target" not in stale
    with pytest.raises(ValueError):
        preview_recovery_plan(SHA,[{**row,"publication_authorized":True}])


def test_evolution_plan_rejects_hidden_case_regression_despite_higher_total():
    from qa.evolution_safety import digest
    from hdvia_evolution_control import plan
    cases=[{"entity_name":"Fixture","domain":"HISTORY","query":f"Synthetic {i}",
            "ok":i>=3} for i in range(300)]
    base={"target_sha":SHA,"questions_evaluated":300,"quality_checks":cases,"passed":297}
    new=[{**row,"ok":i!=299} for i,row in enumerate(cases)]
    candidate={"target_sha":"b"*40,"questions_evaluated":300,"quality_checks":new,"passed":299}
    suite=digest(sorted(digest([r["entity_name"],r["domain"],r["query"]]) for r in cases))
    trial={"candidate_sha":"b"*40,"baseline":base,"candidate":candidate,"suite_sha256":suite}
    report=plan(SHA,quality_trial=trial)["quality_adaptation"]
    assert report["state"]=="HOLD_REGRESSION"
    assert len(report["improved_case_ids"])==3 and len(report["regressed_case_ids"])==1
    assert not report["independent_runner_verified"] and not report["integration_authorized"]
    assert not report["release_authorized"] and report["quality_gaps_closed"]==0
    improved={**candidate,"quality_checks":[{**r,"ok":True} for r in cases],"passed":300}
    report=plan(SHA,quality_trial={**trial,"candidate":improved})["quality_adaptation"]
    assert report["state"]=="IMPROVEMENT_REVIEW_REQUIRED" and not report["formal_acceptance"]
    assert not report["score_delta_authorized"] and not report["data_acquisition_authorized"]


def test_quality_trial_requires_same_exact_suite_and_consistent_outcomes():
    import pytest
    from qa.evolution_safety import digest
    from hdvia_evolution_control import plan
    rows=[{"entity_name":"Fixture","domain":"CULTURE","query":f"Synthetic {i}","ok":True}
          for i in range(300)]
    base={"target_sha":SHA,"questions_evaluated":300,"quality_checks":rows,"passed":300}
    candidate={**base,"target_sha":"b"*40}
    suite=digest(sorted(digest([r["entity_name"],r["domain"],r["query"]]) for r in rows))
    trial={"candidate_sha":"b"*40,"baseline":base,"candidate":candidate,"suite_sha256":suite}
    assert plan(SHA,quality_trial=trial)["quality_adaptation"]["state"]=="HOLD_NO_MEASURED_IMPROVEMENT"
    assert plan(SHA)["quality_adaptation"]["state"]=="NO_COMPARABLE_QUALITY_TRIAL"
    changed=[{**rows[0],"query":"Changed question"},*rows[1:]]
    for invalid in ({**candidate,"quality_checks":changed},{**candidate,"passed":299},
                    {**candidate,"target_sha":SHA}):
        with pytest.raises(ValueError):
            plan(SHA,quality_trial={**trial,"candidate":invalid})
    with pytest.raises(ValueError):
        plan(SHA,quality_trial={**trial,"suite_sha256":"c"*64})



def test_quality_history_remembers_recovered_and_recurring_regressions():
    import pytest
    from copy import deepcopy
    from qa.evolution_safety import digest
    from hdvia_evolution_control import plan
    cases=[{"entity_name":"Fixture","domain":"GUIDE","query":f"Synthetic {i}","ok":True}
           for i in range(300)]
    suite=digest(sorted(digest([r["entity_name"],r["domain"],r["query"]]) for r in cases))
    case_id=lambda i:digest([cases[i]["entity_name"],cases[i]["domain"],cases[i]["query"]])
    def report(sha,failed):
        rows=[{**r,"ok":i not in failed} for i,r in enumerate(cases)]
        return {"target_sha":sha,"questions_evaluated":300,"quality_checks":rows,
                "passed":sum(r["ok"] for r in rows)}
    reports=[report(SHA,{0,1,2}),report("b"*40,{2,299}),report("c"*40,{2}),
             report("d"*40,{299})]
    original=deepcopy(reports)
    def review(seq):
        return plan(SHA,quality_history={"reports":seq,"suite_sha256":suite})["quality_history_review"]
    first=review(reports[:2])
    assert first["state"]=="HOLD_REGRESSION" and first["current_passed"]==298
    recovered=review(reports[:3])
    assert recovered["state"]=="HOLD_PRIOR_REGRESSION_REVIEW"
    assert recovered["open_regression_case_ids"]==[]
    assert recovered["rounds"][1]["recovered_case_ids"]==[case_id(299)]
    result=review(reports)
    assert result["state"]=="HOLD_REGRESSION" and result["current_passed"]==299
    assert result["open_regression_case_ids"]==[case_id(299)]
    assert result["rounds"][-1]["recurring_regression_case_ids"]==[case_id(299)]
    assert result["historical_regression_case_ids"]==[case_id(299)]
    assert result==review(reports) and reports==original
    assert "Synthetic" not in str(result)
    assert result["quality_gaps_closed"]==0
    for key in ("persisted","formal_acceptance","integration_authorized","execution_authorized",
                "score_delta_authorized","publication_authorized","release_authorized"):
        assert result[key] is False
    good=[reports[0],report("e"*40,{1,2}),report("f"*40,{2})]
    assert review(good)["state"]=="IMPROVEMENT_REVIEW_REQUIRED"
    assert review([reports[0],report("e"*40,{0,1,2})])["state"]=="HOLD_NO_MEASURED_IMPROVEMENT"
    for bad in ([reports[0],reports[1],reports[1]], [reports[0],{**reports[1],"passed":300}],
                [reports[0],{**reports[1],"quality_checks":reports[1]["quality_checks"][:-1]}]):
        with pytest.raises(ValueError):
            review(bad)



def test_quality_history_persistence_requires_stopped_isolated_qa(monkeypatch):
    import pytest
    from hdvia_evolution_control import retain_quality_history
    from knowledge_ledger import LedgerUnavailable
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    for environment,stop in (("production","1"),("preview","1"),("qa","0")):
        monkeypatch.setenv("VERCEL_ENV",environment)
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP",stop)
        with pytest.raises(LedgerUnavailable):
            retain_quality_history(SHA,[],expected_suite_sha256="a"*64)


def test_scoped_patch_review_large_real_source_keeps_original_limit():
    import hashlib
    from pathlib import Path
    import pytest
    from qa.evolution_safety import proposal_request, scoped_patch_review, static_review, MAX_SOURCE_BYTES
    from qa.evolution_patch_trial import build_trials, _extract
    source=(Path(__file__).resolve().parents[1]/"conversation_engine.py").read_text()
    assert len(source.encode())>MAX_SOURCE_BYTES
    request=proposal_request(SHA,"evolution:"+"a"*64,"ANSWER_EXECUTION_REPAIR")
    target="_route_alternative_requested"
    old=_extract(source,target)
    patch={"target":target,"before_sha256":hashlib.sha256(old.encode()).hexdigest(),
           "replacement":old.replace('"lộ trình thay thế",','"lộ trình thay thế", "lộ trình khác",')}
    with pytest.raises(ValueError,match="Source size limit"):
        static_review(request,"conversation_engine.py",source,source+"\n")
    report=scoped_patch_review(request,"conversation_engine.py",source,patch,
                               expected_base_sha256=hashlib.sha256(source.encode()).hexdigest())
    assert report["state"]=="STATIC_REVIEW_ONLY_INDEPENDENT_TEST_REQUIRED"
    assert report["scope_before_bytes"]<MAX_SOURCE_BYTES and not report["execution_authorized"]
    assert report["base_sha256"]!=report["candidate_sha256"] and not report["security_verified"]
    trials=build_trials(source,SHA)
    assert len({r["candidate_sha256"] for r in trials})==4
    assert all(not r["review"]["source_write_authorized"] for r in trials[1:])
    assert (Path(__file__).resolve().parents[1]/"conversation_engine.py").read_text()==source


def test_scoped_patch_rejects_stale_escaped_or_changed_interface_and_detects_repeated_sensitive_call():
    import hashlib
    import pytest
    from qa.evolution_safety import proposal_request,scoped_patch_review
    request=proposal_request(SHA,"evolution:"+"a"*64,"ANSWER_EXECUTION_REPAIR")
    old="def f(x):\n    return open(x)\n"
    source=old+"\ndef g():\n    return 0\n"
    def review(replacement,**overrides):
        patch={"target":"f","before_sha256":hashlib.sha256(old.encode()).hexdigest(),
               "replacement":replacement,**overrides}
        return scoped_patch_review(request,"conversation_engine.py",source,patch,
                                   expected_base_sha256=hashlib.sha256(source.encode()).hexdigest())
    for bad in ("def f(y):\n    return y\n", "def f(x):\n    return 2\ng=3\n",
                "@something\ndef f(x):\n    return 2\n", "def f(x):\n    return (\n", old):
        with pytest.raises(ValueError):
            review(bad)
    with pytest.raises(ValueError,match="Stale function digest"):
        review("def f(x):\n    return 2\n",before_sha256="0"*64)
    with pytest.raises(ValueError,match="Trusted baseline digest mismatch"):
        scoped_patch_review(request,"conversation_engine.py",source,{},expected_base_sha256="0"*64)
    held=review("def f(x):\n    open(x)\n    return open(x)\n")
    assert held["state"]=="HOLD_NEW_CAPABILITY_REVIEW" and held["new_sensitive_call_names"]==["open"]
    assert not held["execution_authorized"]
    # Method-local review cannot alter the rest of its class or module.
    method="    def f(self, x):\n        return x\n"
    source="class C:\n"+method+"\n    def g(self):\n        return 0\n"
    report=scoped_patch_review(request,"conversation_engine.py",source,
        {"target":"C.f","before_sha256":hashlib.sha256(method.encode()).hexdigest(),
         "replacement":"def f(self, x):\n    return x+1\n"},
        expected_base_sha256=hashlib.sha256(source.encode()).hexdigest())
    assert report["target"]=="C.f" and not report["source_write_authorized"]


def test_scoped_patch_counts_rendered_utf8_bytes_and_uses_python_line_boundaries():
    import hashlib
    import pytest
    from qa.evolution_safety import MAX_SOURCE_BYTES, _scope_candidate, proposal_request

    request=proposal_request(SHA,"evolution:"+"a"*64,"ANSWER_EXECUTION_REPAIR")
    prefix='label = "Dòng\u2028phân cách"\nclass C:\n'
    method="    def f(self, x):\n        return x\n"
    baseline=prefix+method
    baseline_digest=hashlib.sha256(baseline.encode()).hexdigest()
    patch={"target":"C.f","before_sha256":hashlib.sha256(method.encode()).hexdigest()}
    replacement="def f(self, x):\n    return x+1\n"
    report,candidate=_scope_candidate(request,"conversation_engine.py",baseline,
        {**patch,"replacement":replacement},expected_base_sha256=baseline_digest)
    assert candidate==prefix+"    def f(self, x):\n        return x+1\n"
    assert report["scope_after_bytes"]==len(candidate.encode())-len(prefix.encode())

    large=replacement+"#"+"a"*(MAX_SOURCE_BYTES-len(replacement)-2)+"\n"
    assert len(large.encode())==MAX_SOURCE_BYTES
    with pytest.raises(ValueError,match="Rendered patch size limit"):
        _scope_candidate(request,"conversation_engine.py",baseline,{**patch,"replacement":large},
            expected_base_sha256=baseline_digest)


def test_scoped_trial_never_falls_back_to_direct_execution(monkeypatch):
    import subprocess
    import pytest
    from qa import evolution_patch_trial
    monkeypatch.setattr(evolution_patch_trial.shutil,"which",lambda name,**_: "/usr/bin/"+name)
    if not evolution_patch_trial.Path("/usr/bin/python3").is_file():
        # The fail-closed path is itself the contract on non-Linux hosts.
        with pytest.raises(RuntimeError,match="HOLD_ISOLATION_UNAVAILABLE"):
            evolution_patch_trial._run_isolated("raise AssertionError('must not run')")
        return
    calls=[]
    def fail(args,**kwargs):
        calls.append(args)
        assert "--disable-userns" in args and "--cap-drop" in args and "--clearenv" in args
        assert "bwrap" in args[3]
        assert kwargs["env"]=={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"}
        raise subprocess.CalledProcessError(1,args)
    monkeypatch.setattr(evolution_patch_trial.subprocess,"run",fail)
    with pytest.raises(RuntimeError,match="HOLD_ISOLATION_OR_TRIAL_FAILED"):
        evolution_patch_trial._run_isolated("raise AssertionError('must not run')")
    assert len(calls)==1
