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

if __name__=="__main__":
    unittest.main()
