"""Integration of the real scheduled learning entry point with shadow routing.

Uses public inventory identities, an isolated temporary warehouse, and mocked
source transport at the collector boundary. No production writes or live calls.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import autonomous_learning_loop as loop
from source_research_engine import SourceResearchEngine

class RuntimeIntegration(unittest.TestCase):
    def test_public_gap_cycle_shadow_is_observational(self):
        inventory=loop.inventory()
        # Actual inventory identities, only ordinary tourism/history gaps.
        eligible=[]
        seen=set()
        for r in inventory["gaps"]:
            if r.get("kind") not in {"destination","tourism-hub"} or not r.get("province") or not r.get("name"):
                continue
            # Select an actual missing topic; do not manufacture history gaps.
            fields=[field for field in ("history","culture","overview","highlights")
                    if field in r.get("missing_catalog_fields",[])]
            identity=(r["name"],r["province"],r["kind"])
            if fields and identity not in seen:
                seen.add(identity)
                eligible.append({**r,"missing_catalog_fields":[fields[0]]})
        self.assertGreaterEqual(len(eligible),2,"Need two distinct public catalog gaps")
        sample={"gaps":eligible[:2]}
        def run(enabled):
            calls=[]
            def collect(_self,task,*,limit):
                self.assertEqual(limit,2)
                self.assertFalse(task["curator_approved_for_publication"])
                self.assertIn("recognition_gap_key",task)
                calls.append(task["task_id"])
                # One reachable source with no relevant observations; one
                # unavailable source. Do not fabricate factual evidence.
                return {"sources":[{"source":"wikipedia","result":{"ok":len(calls)==1}}],
                        "observations":[]}
            with tempfile.TemporaryDirectory() as d:
                root=Path(d)
                env={"HDVIA_RESEARCH_EXECUTION_CAP":"8",
                     "HDVIA_RESEARCH_SOURCE_LIMIT":"2",
                     "HDVIA_RESEARCH_ADVISORY_SHADOW":"1" if enabled else "0"}
                with patch.dict(os.environ,env,clear=True), \
                     patch.object(loop,"BASE",root), \
                     patch.object(loop,"discover_entities",return_value=[]), \
                     patch.object(loop,"inventory",return_value=sample), \
                     patch.object(SourceResearchEngine,"collect",new=collect), \
                     patch("urllib.request.urlopen",side_effect=AssertionError("unexpected live network")), \
                     patch("urllib.request.OpenerDirector.open",side_effect=AssertionError("unexpected live network")), \
                     contextlib.redirect_stdout(io.StringIO()):
                    loop.main()
                    report_path=root/"data/acquisition/autonomous_learning_loop.json"
                    queue_path=root/"data/acquisition/recognition_gap_queue.json"
                    report=json.loads(report_path.read_text())
                    queue=json.loads(queue_path.read_text())
                    history_path=root/"data/acquisition/research_method_history.json"
                    if enabled:
                        first_history=json.loads(history_path.read_text())
                        self.assertEqual(first_history["tracked_tasks"],2)
                        self.assertEqual(first_history["distinct_methods"],2)
                        self.assertFalse(first_history["gemini_ready"])
                        first_calls=list(calls)
                        calls.clear()
                        loop.main()
                        second_history=json.loads(history_path.read_text())
                        self.assertEqual(first_calls,calls)
                        self.assertEqual(second_history["tracked_tasks"],2)
                        self.assertEqual(second_history["distinct_methods"],2)
                        self.assertTrue(all(r["attempts"]==2 for r in second_history["entries"].values()))
                        self.assertTrue(all(len(r["observations"])==1 and r["observations"][0]["count"]==2
                                            for r in second_history["entries"].values()))
                        self.assertFalse(second_history["gemini_ready"])
                    else:
                        self.assertFalse(history_path.exists())
                return report,queue,calls
        baseline,base_queue,base_calls=run(False)
        challenger,shadow_queue,shadow_calls=run(True)
        self.assertEqual(len(base_calls),2)
        self.assertEqual(base_calls,shadow_calls)
        self.assertEqual(base_queue,shadow_queue)
        self.assertEqual(baseline["execution"],challenger["execution"])
        self.assertNotIn("research_advisory_shadow",baseline)
        result=challenger["research_advisory_shadow"]
        self.assertEqual(result["observed_results"],2)
        self.assertEqual(result["lanes"],{"DISCOVER_APPROVED_SOURCE":1,"WAIT_PROVIDER_RECOVERY":1})
        self.assertEqual(result["additional_source_requests"],0)
        self.assertEqual(result["external_ai_calls"],0)
        self.assertEqual(result["published"],0)
        self.assertFalse(result["gemini_ready"])
        self.assertFalse(result["execution_authorized"])
        print(json.dumps({"policy":"REAL_LOOP_INTEGRATION_WITH_SIMULATED_SOURCE_TRANSPORT",
                          "inventory_cases":2,"actual_loop_runs":3,"history_replay_verified":True,
                          "baseline_collector_calls":len(base_calls),
                          "shadow_collector_calls":len(shadow_calls),
                          "same_queue_and_execution":True,"shadow_lanes":result["lanes"],
                          "external_ai_calls":0,"live_source_calls":0,
                          "production_writes":0,"publication_authorized":False}))


    def test_ranked_reference_keeps_exact_label_first(self):
        from recognition_gap_queue import plan
        from research_completion_ledger import ResearchCompletionLedger
        from public_apis import PublicProvider
        from research_advisory_bridge import plan_runtime_gaps, update_runtime_history, plan_reference_reads
        eligible=[r for r in loop.inventory()["gaps"] if r.get("kind")=="destination"
                  and r.get("province") and "history" in r.get("missing_catalog_fields",[])]
        self.assertTrue(eligible)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            tasks,_,_=plan(root,{"gaps":[{**eligible[0],"missing_catalog_fields":["history"]}]},ResearchCompletionLedger(root),1)
            task={**tasks[0],"research_alternate_source":"wikipedia"}
            payload={"ok":True,"data":{"query":{"search":[
                {"title":task["province"],"pageid":11},
                {"title":task["entity"],"pageid":900},
                {"title":"Chủ đề khác","pageid":42}]}}}
            with patch.dict(os.environ,{"HDVIA_RESEARCH_ADVISORY_SHADOW":"1","HDVIA_RESEARCH_ALTERNATE_ENABLED":"1"},clear=True), \
                 patch.object(PublicProvider,"get",return_value=payload) as get, \
                 patch("source_research_engine._resolve_coordinates",side_effect=AssertionError("unexpected geocoding")):
                result=SourceResearchEngine().collect(task)
            self.assertEqual(get.call_count,1)
            self.assertEqual(result["sources"][0]["result"]["data"]["reference_ids"],[900,11,42])
            self.assertEqual(result["observations"],[])
            execution={"collected":[{"task_id":task["task_id"],"internet_pipeline":{
                "fetch":{"sources":[{"source":"wikipedia","ok":True,"data":result["sources"][0]["result"]["data"]}]},
                "evidence":{},"promotion":{"promoted":False}}}]}
            report=plan_runtime_gaps([task],execution)
            self.assertEqual(report["rows"][0]["reference_ids"],["page:900","page:11","page:42"])
            history=update_runtime_history({},report)
            reads=plan_reference_reads(tasks,json.loads(json.dumps(history)))
            self.assertEqual(reads["rows"][0]["reference_id"],"page:900")
            self.assertFalse(reads["rows"][0]["claim_verified"])
            self.assertFalse(reads["rows"][0]["publication_authorized"])
            print(json.dumps({"policy":"RANKED_REFERENCE_REPLAY_QA","exact_title_first":True,
                              "provider_order_retained":True,"verified_claims":0,"live_source_calls":0}))

    def test_alternate_replaces_existing_pass(self):
        from research_completion_ledger import ResearchCompletionLedger
        from recognition_gap_queue import plan
        from public_apis import PublicProvider
        eligible=[r for r in loop.inventory()["gaps"] if r.get("kind")=="destination"
                  and r.get("province") and "history" in r.get("missing_catalog_fields",[])]
        self.assertTrue(eligible)
        sample={"gaps":[{**eligible[0],"missing_catalog_fields":["history"]}]}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            tasks,_,_=plan(root,sample,ResearchCompletionLedger(root),1)
            self.assertEqual(len(tasks),1)
            task=tasks[0]
            history={"policy":"RUNTIME_RESEARCH_HISTORY_ONLY","entries":{task["task_id"]:{
                "candidate_id":task["candidate_id"],"attempts":1,"observations":[{
                    "method_id":"EXISTING_DOMAIN_COLLECTOR","source_ids":["wikipedia"],
                    "action":"DISCOVER_APPROVED_SOURCE","count":1}]}}}
            path=root/"data/acquisition/research_method_history.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(history))
            seen=[]
            def fake_get(provider,request_path,params,**kwargs):
                self.assertEqual(provider.name,"wikidata")
                self.assertEqual(request_path,"/w/api.php")
                self.assertEqual(params["search"],task["entity"]+" "+task["province"])
                self.assertEqual(kwargs,{"timeout":8,"max_attempts":1,"follow_redirects":False})
                seen.append(provider.name)
                return {"ok":True,"data":{"search":[{"id":"Q12345"},{"id":"Q12345"},{"id":"invalid"}]}}
            env={"HDVIA_RESEARCH_EXECUTION_CAP":"4","HDVIA_RESEARCH_SOURCE_LIMIT":"2",
                 "HDVIA_RESEARCH_ADVISORY_SHADOW":"1","HDVIA_RESEARCH_ALTERNATE_ENABLED":"1"}
            with patch.dict(os.environ,env,clear=True), \
                 patch.object(loop,"BASE",root), \
                 patch.object(loop,"discover_entities",return_value=[]), \
                 patch.object(loop,"inventory",return_value=sample), \
                 patch.object(PublicProvider,"get",new=fake_get), \
                 patch("source_research_engine._resolve_coordinates",side_effect=AssertionError("unexpected geocoding")), \
                 patch("urllib.request.urlopen",side_effect=AssertionError("unexpected live network")), \
                 patch("urllib.request.OpenerDirector.open",side_effect=AssertionError("unexpected live network")), \
                 contextlib.redirect_stdout(io.StringIO()):
                loop.main()
            self.assertEqual(seen,["wikidata"])
            report=json.loads((root/"data/acquisition/autonomous_learning_loop.json").read_text())
            self.assertEqual(report["execution"]["executed_tasks"],1)
            self.assertEqual(report["execution"]["promoted_claims"],0)
            rows=report["research_advisory_shadow"]["rows"]
            self.assertEqual(rows[0]["method_id"],"SCOPED_ALTERNATE_TEXT_SEARCH")
            self.assertEqual(rows[0]["reference_ids"],["Q12345"])
            self.assertEqual(rows[0]["action"],"REVIEW_REFERENCE_CANDIDATES")
            record=json.loads(path.read_text())["entries"][task["task_id"]]
            self.assertEqual(record["attempts"],2)
            self.assertEqual(len(record["observations"]),2)
            self.assertEqual(record["observations"][-1]["reference_ids"],["Q12345"])
            read_calls=[]
            def fake_read(provider,request_path,params,**kwargs):
                self.assertEqual(provider.name,"wikidata")
                self.assertEqual(request_path,"/w/api.php")
                self.assertEqual(params["action"],"wbgetentities")
                self.assertEqual(params["ids"],"Q12345")
                self.assertEqual(kwargs,{"timeout":8,"max_attempts":1,"follow_redirects":False})
                read_calls.append(params["ids"])
                return {"ok":True,"data":{"entities":{"Q12345":{"id":"Q12345",
                    "lastrevid":123,"labels":{"vi":{"value":task["entity"]}},
                    "descriptions":{"vi":{"value":"Địa danh thuộc "+task["province"]}}}}}}
            with patch.dict(os.environ,env,clear=True), \
                 patch.object(loop,"BASE",root), \
                 patch.object(loop,"discover_entities",return_value=[]), \
                 patch.object(loop,"inventory",return_value=sample), \
                 patch.object(PublicProvider,"get",new=fake_read), \
                 patch("source_research_engine._resolve_coordinates",side_effect=AssertionError("unexpected geocoding")), \
                 patch("urllib.request.urlopen",side_effect=AssertionError("unexpected live network")), \
                 patch("urllib.request.OpenerDirector.open",side_effect=AssertionError("unexpected live network")), \
                 contextlib.redirect_stdout(io.StringIO()):
                loop.main()
            self.assertEqual(read_calls,["Q12345"])
            rereport=json.loads((root/"data/acquisition/autonomous_learning_loop.json").read_text())
            self.assertEqual(rereport["execution"]["executed_tasks"],1)
            self.assertEqual(rereport["execution"]["promoted_claims"],0)
            read_row=rereport["research_advisory_shadow"]["rows"][0]
            self.assertEqual(read_row["method_id"],"SCOPED_REFERENCE_READ")
            self.assertEqual(read_row["action"],"REVIEW_IDENTITY_CANDIDATE")
            self.assertEqual(read_row["reference_assessment"]["revision"],123)
            self.assertFalse(read_row["claim_verified"])
            self.assertFalse(read_row["publication_authorized"])
            stored=json.loads(path.read_text())
            self.assertEqual(stored["distinct_methods"],3)
            assessment=stored["entries"][task["task_id"]]["observations"][-1]["reference_assessment"]
            self.assertEqual(assessment,read_row["reference_assessment"])
            self.assertEqual(len(assessment["record_sha256"]),64)
            independent=rereport["research_independent_identity_plan"]
            self.assertEqual(independent["planned_tasks"],1)
            self.assertEqual(independent["rows"][0]["reference_assessment"],assessment)
            leads=independent["rows"][0]["publisher_leads"]
            self.assertEqual({r["source_id"] for r in leads},{"unesco","open_data_tourism","vietnam_tourism_platform"})
            self.assertTrue(all(r["source_family"]!="wikimedia" and not r["read_authorized"] and not r["independence_verified"] for r in leads))
            self.assertEqual(independent["source_calls"],0)
            from research_advisory_bridge import plan_reference_reads, plan_independent_identity_checks
            self.assertEqual(plan_independent_identity_checks([task],stored),independent)
            print(json.dumps({"policy":"INDEPENDENT_IDENTITY_PLANNING_QA",
                              "retained_assessment":True,"publisher_leads":len(leads),
                              "authorized_reads":0,"verified_independent_sources":0,
                              "published_claims":0}))
            self.assertEqual(plan_reference_reads([task],stored)["planned_reads"],0)
            print(json.dumps({"policy":"REFERENCE_READ_RUNTIME_INTEGRATION",
                              "simulated_reads":1,"retained_reference_reused":True,
                              "distinct_methods":3,"identity_candidates":1,
                              "identity_verified":0,"published_claims":0,
                              "live_source_calls":0,"external_ai_calls":0}))
            with patch.dict(os.environ,{},clear=True):
                with self.assertRaises(ValueError):
                    SourceResearchEngine().collect({**task,"research_alternate_source":"wikidata"})
            print(json.dumps({"policy":"ALTERNATE_REFERENCE_RUNTIME_INTEGRATION",
                              "existing_tasks":1,"simulated_source_calls":1,
                              "distinct_methods":2,"reference_candidates":1,
                              "geocoding_calls":0,"published_claims":0,
                              "external_ai_calls":0,"live_source_calls":0}))


if __name__=="__main__":
    unittest.main()
