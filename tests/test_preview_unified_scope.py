import unittest
from qa.preview_unified_cycle import require_scope,BRANCH

class UnifiedPreviewScopeTests(unittest.TestCase):
    def test_requires_manual_exact_scope(self):
        sha="a"*40
        env={"HDVIA_UNIFIED_PREVIEW_SHA":sha,"GITHUB_SHA":sha,"GITHUB_ACTIONS":"true",
             "GITHUB_REPOSITORY":"thanhhaitk01/hdvia","GITHUB_EVENT_NAME":"workflow_dispatch",
             "GITHUB_REF":BRANCH,"VERCEL_ENV":"qa","HDVIA_AUTOMATION_STOP":"0",
             "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres"}
        require_scope(env,sha)
        for key,value in (("VERCEL_ENV","production"),("GITHUB_REF","refs/heads/main"),
                          ("GITHUB_EVENT_NAME","pull_request"),("HDVIA_UNIFIED_PREVIEW_SHA","b"*40),
                          ("HDVIA_AUTOMATION_STOP","1"),("HDVIA_TASK_CHECKPOINT_BACKEND","file")):
            with self.subTest(key=key),self.assertRaises(RuntimeError):
                require_scope({**env,key:value},sha)


class UnifiedCatalogProgressTests(unittest.TestCase):
    def test_backpressure_before_provider(self):
        from qa.preview_unified_cycle import review_capacity
        sha="a"*40
        self.assertEqual(review_capacity({},sha),2)
        prior={"target_sha":sha,"learning_handoff":{"target_sha":sha,"review_identities":[
            {"task_id":str(i),"question":"Fixture?"} for i in range(24)]}}
        self.assertEqual(review_capacity(prior,sha),0)
        prior["learning_handoff"]["review_identities"].pop()
        self.assertEqual(review_capacity(prior,sha),1)
        with self.assertRaises(RuntimeError):
            review_capacity(prior,"b"*40)

    def test_cursor_waits_for_contiguous_receipts(self):
        from qa.preview_unified_cycle import catalog_cursor
        a={"task_id":"a","recognition_gap_key":"gap:a"}
        b={"task_id":"b","recognition_gap_key":"gap:b"}
        self.assertEqual(catalog_cursor("old",[a,b],{"executed_tasks":1,"collected":[b]},{}),"old")
        self.assertEqual(catalog_cursor("old",[a,b],{"executed_tasks":1,"collected":[a]},{}),"gap:a")
        self.assertEqual(catalog_cursor("old",[a,b],{"executed_tasks":1,"collected":[b]},
            {"pending_reviews":[{"task_id":"a"}]}),"gap:b")
        with self.assertRaises(ValueError):
            catalog_cursor("old",[a,b],{"executed_tasks":1,"collected":[{"task_id":"other"}]},{})

    def test_existing_review_is_not_collected_again(self):
        from unittest.mock import Mock
        from qa.preview_unified_cycle import catalog_batch
        orch=Mock()
        orch.completion_ledger.pending_quality_review.return_value={"record_id":"fixture"}
        out=catalog_batch(orch,[{"task_id":"a"}])
        self.assertEqual(out["executed_tasks"],0)
        orch.execute_research_cycle.assert_not_called()

    def test_all_children_are_requested_without_permission_changes(self):
        from unittest.mock import Mock
        from qa.preview_unified_cycle import catalog_batch
        orch=Mock()
        orch.completion_ledger.pending_quality_review.return_value=None
        t={"task_id":"a","review_lane":True,"review_source_allowlist":["wikipedia"],
           "publication_authorized":False}
        catalog_batch(orch,[t])
        orch.execute_research_cycle.assert_called_once_with({"research":{"tasks":[t]}},
            max_tasks=1,source_limit=1,followup_task_limit=6)


class InputOutputRepairTests(unittest.TestCase):
    def test_retrieval_failure_not_pure_knowledge_gap(self):
        from self_qa_loop import answer_repair_routes
        result={"knowledge_input_diagnostics":{"state":"LEDGER_UNAVAILABLE"}}
        self.assertEqual(answer_repair_routes(result,["knowledge_gap_declared"],"STABLE_KNOWLEDGE"),
            ["RETRIEVAL_RUNTIME_REPAIR","RECHECK_EVIDENCE_AFTER_RETRIEVAL_REPAIR"])
        self.assertEqual(answer_repair_routes({},["knowledge_gap_declared"],"STABLE_KNOWLEDGE"),
            ["EVIDENCE_AND_SCOPE_REVIEW"])
        self.assertEqual(answer_repair_routes({},["intent:FOOD"],"STABLE_KNOWLEDGE"),
            ["INTENT_OR_IDENTITY_REVIEW"])

    def test_manual_scope_cannot_activate_without_exact_approval(self):
        from unittest.mock import patch
        from qa.frozen_answer_scope import manual_scope, manual_review_enabled
        with patch.dict("os.environ",{"VERCEL_ENV":"production"},clear=True):
            with self.assertRaises(RuntimeError):
                with manual_scope("a"*40,{},{}):
                    pass
            self.assertFalse(manual_review_enabled())


class CatalogRecoveryClosureTests(unittest.TestCase):
    def test_no_progress_without_durable_review(self):
        from qa.preview_unified_cycle import confirm_catalog_review_receipts
        with self.assertRaises(RuntimeError):
            confirm_catalog_review_receipts({"collected":[{"task_id":"a"}]},{"pending_reviews":[]})
        confirm_catalog_review_receipts({"collected":[{"task_id":"a"}]},
                                        {"pending_reviews":[{"task_id":"a"}]})

    def test_completed_collection_recovered_for_review_after_restart(self):
        from recognition_gap_queue import plan
        from unittest.mock import Mock
        from tempfile import TemporaryDirectory
        inventory={"gaps":[{"name":"Điểm mẫu","province":"Huế","kind":"destination",
                            "missing_catalog_fields":["history"]}]}
        ledger=Mock()
        ledger.is_completed.return_value=True
        ledger.pending_quality_review.return_value={"record_id":"r1"}
        with TemporaryDirectory() as tmp:
            self.assertEqual(plan(tmp,inventory,ledger,2)[0],[])
            tasks=plan(tmp,inventory,ledger,2,retain_pending_review=True)[0]
            self.assertEqual(len(tasks),1)
            self.assertEqual(plan(tmp,inventory,ledger,2,retain_pending_review=True,
                                  skip_task_ids={tasks[0]["task_id"]})[0],[])


class DurableChildScopeTests(unittest.TestCase):
    def test_recovery_never_widens_authority(self):
        from qa.unified_learning_handoff import reconcile_catalog_children,_key
        from unittest.mock import Mock
        parent={"task_id":"p","question":"Fixture?","entity_id":"gap:fixture",
                "candidate_id":"gap:fixture","question_id":"gap:fixture:history",
                "recognition_gap_key":"gap:fixture:history",
                "identity_resolution_status":"UNRESOLVED","curator_approved_for_publication":False}
        child={**parent,"task_id":"c","question":"Child?","parent_task_id":"p",
               "review_lane":True,"review_source_allowlist":["wikipedia"],"review_only":True,
               "execution_authorized":False,"source_read_authorized":False,
               "publication_authorized":False,"publication_policy":"REVIEW_REQUIRED"}
        store=Mock()
        store.research_tasks.return_value=[{"task_key":_key("c"),"revision":1,"payload":child}]
        first=reconcile_catalog_children(store,[parent])
        self.assertEqual(first,reconcile_catalog_children(store,[parent],prior_receipts=first))
        child["source_read_authorized"]=True
        with self.assertRaises(ValueError):
            reconcile_catalog_children(store,[parent],prior_receipts=first)
        store.append.assert_not_called()


class EditorialHoldQueueTests(unittest.TestCase):
    def test_transfer_frees_active_slot_only_with_current_independent_receipt(self):
        from qa.editorial_hold_queue import transfer_reviewed_holds,hold_key
        from qa.unified_review_feedback import digest,REVIEW_KEY
        from qa.preview_unified_cycle import review_capacity
        from unittest.mock import Mock
        sha="a"*40
        identity={"task_id":"p","entity_id":"gap:test","domain":"HISTORY","question":"Fixture?"}
        current={**identity,"completion_id":"c","record_id":"r","next_action":"REVIEW_MISSING_EVIDENCE",
            "review_only":True,"execution_authorized":False,"source_read_authorized":False,
            "publication_authorized":False,"quality_gap_closed":False}
        review={"task_id":"p","state":"HOLD_RESEARCH_OR_EDITORIAL_REVIEW","record_id":"r",
            "completion_id":"c","next_action":"REVIEW_MISSING_EVIDENCE","receipt_sha256":digest(current),
            "editorial":{"editorial_action":"EXACT_EVIDENCE_REQUIRED"},"actual_answer_retested":False,
            "review_only":True,"execution_authorized":False,"source_read_authorized":False,
            "publication_authorized":False,"quality_gap_closed":False}
        prior={"target_sha":sha,"learning_handoff":{"target_sha":sha,"review_identities":[identity],
            "pending_reviews":[{"task_id":"p"}],"retained_child_receipts":[{"parent_task_id":"p","task_id":"c1"}]}}
        store=Mock()
        store.current.return_value={"task_key":REVIEW_KEY,"payload":{"target_sha":sha,"handoff_revision":1,
            "state":"INDEPENDENT_REVIEW_REQUIRED","publication_authorized":False,"quality_gaps_closed":0,"rows":[review]}}
        store.append.return_value="COMMITTED"
        completion=Mock()
        completion.pending_quality_review.return_value=current
        updated,n=transfer_reviewed_holds(store,completion,prior,sha=sha,handoff_revision=1)
        self.assertEqual(n,1)
        self.assertEqual(updated["learning_handoff"]["editorial_hold_ids"],["p"])
        self.assertEqual(updated["learning_handoff"]["review_identities"],[])
        self.assertEqual(prior["learning_handoff"]["review_identities"],[identity])
        key,payload=store.append.call_args.args
        self.assertEqual(key,hold_key(sha,"p"))
        self.assertEqual(payload["child_receipts"],prior["learning_handoff"]["retained_child_receipts"])
        self.assertFalse(payload["quality_gap_closed"])
        completion.pending_quality_review.return_value={**current,"record_id":"new"}
        store.append.reset_mock()
        self.assertEqual(transfer_reviewed_holds(store,completion,prior,sha=sha,handoff_revision=1)[1],0)
        store.append.assert_not_called()


class PairedCollectorReferenceAuthorizationTests(unittest.TestCase):
    def test_only_approved_collector_gets_reference_flags(self):
        from qa.unified_cycle_pair import run_pair
        sha="a"*40
        env={"HDVIA_UNIFIED_PREVIEW_SHA":sha,"GITHUB_SHA":sha,"GITHUB_ACTIONS":"true",
             "GITHUB_REPOSITORY":"thanhhaitk01/hdvia","GITHUB_EVENT_NAME":"workflow_dispatch",
             "GITHUB_REF":BRANCH,"VERCEL_ENV":"qa","HDVIA_AUTOMATION_STOP":"0",
             "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres"}
        flags=("HDVIA_RESEARCH_ADVISORY_SHADOW","HDVIA_RESEARCH_ALTERNATE_ENABLED")
        calls=[]
        def runner(module, passed):
            calls.append(module)
            if module=="qa.preview_unified_cycle":
                self.assertTrue(all(passed.get(k)=="1" for k in flags))
                return {"state":"CYCLE_REVIEW_REQUIRED","target_sha":sha,"publication_authorized":False,
                        "published":0,"external_ai_calls":0,"production_writes":0,
                        "quality_gaps_closed":0,"handoff_revision":1,"executed_tasks":1}
            self.assertTrue(all(k not in passed for k in flags))
            return {"state":"INDEPENDENT_REVIEW_REQUIRED","target_sha":sha,"handoff_revision":1,
                    "publication_authorized":False,"all_processes_running":False,
                    "quality_gaps_closed":0,"score_delta":0,"reviewed":1,"actual_answer_retests":0}
        for flag in flags:
            env[flag]="0"
        out=run_pair(env,sha,runner=runner)
        self.assertEqual(len(calls),2)
        self.assertFalse(out["publication_authorized"])
        self.assertTrue(all(env[k]=="0" for k in flags))
        calls.clear()
        with self.assertRaises(RuntimeError):
            run_pair({**env,"VERCEL_ENV":"production"},sha,runner=runner)
        self.assertEqual(calls,[])

    def test_reference_scope_failure_is_classified(self):
        from qa.unified_cycle_pair import failure_code
        self.assertEqual(failure_code(ValueError("unauthorized alternate reference search")),
                         "QA_ALTERNATE_REFERENCE_SCOPE_DENIED")
        self.assertEqual(failure_code(ValueError("invalid public catalog identity")),
                         "QA_PUBLIC_CATALOG_IDENTITY_INVALID")
        self.assertEqual(failure_code(ValueError("arbitrary secret detail")),
                         "QA_STAGE_UNCLASSIFIED")


class ExplicitPreviewStopTests(unittest.TestCase):
    def test_missing_empty_or_invalid_stop_blocks_all_preview_stages(self):
        from unittest.mock import Mock
        from qa.unified_cycle_pair import run_pair
        from qa.unified_review_feedback import run_independent_cycle
        sha = "a" * 40
        scope = {"HDVIA_UNIFIED_PREVIEW_SHA": sha, "GITHUB_SHA": sha,
                 "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "thanhhaitk01/hdvia",
                 "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": BRANCH,
                 "VERCEL_ENV": "qa", "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "postgres",
                 "HDVIA_TASK_CHECKPOINT_BACKEND": "postgres"}
        for stop in ({}, {"HDVIA_AUTOMATION_STOP": ""}, {"HDVIA_AUTOMATION_STOP": "1"},
                     {"HDVIA_AUTOMATION_STOP": "false"}):
            env = {**scope, **stop}
            runner, store = Mock(), Mock()
            with self.subTest(stop=stop):
                with self.assertRaisesRegex(RuntimeError, "Explicit exact-revision isolated"):
                    require_scope(env, sha)
                with self.assertRaisesRegex(RuntimeError, "Isolated exact-revision QA"):
                    run_pair(env, sha, runner=runner)
                with self.assertRaisesRegex(ValueError, "Explicit isolated QA"):
                    run_independent_cycle(store, Mock(), Mock(), lookup=Mock(), sha=sha, env=env)
                runner.assert_not_called()
                store.assert_not_called()

    def test_workflow_requires_explicit_stop_before_preview_job(self):
        from pathlib import Path
        source = (Path(__file__).resolve().parents[1] / ".github/workflows/hdvia-continuous-self-qa.yml").read_text()
        preview = source.split("\n  unified-preview-worker:\n", 1)[1]
        self.assertIn("vars.HDVIA_AUTOMATION_STOP == '0'", preview)
        self.assertNotIn("vars.HDVIA_AUTOMATION_STOP == ''", preview)
        self.assertNotIn("vars.HDVIA_AUTOMATION_STOP || '0'", preview)
