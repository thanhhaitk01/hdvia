"""Hash-linked event journal tests against real publisher and consumer."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from knowledge_event_bus import KnowledgeEventBus, read_knowledge_events, event_digest
from knowledge_sync_engine import KnowledgeSyncEngine


class EventChainTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bus=KnowledgeEventBus(Path(self.tmp.name))

    def write(self, rows):
        self.bus.path.write_text("".join(json.dumps(r,ensure_ascii=False)+"\n" for r in rows),encoding="utf-8")

    def test_clean_foundation_first_event_sync_and_restart(self):
        import os
        from unittest.mock import patch
        root = Path(self.tmp.name)
        with patch.dict(os.environ, {"HDVIA_TASK_CHECKPOINT_BACKEND": "file",
                                    "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "file"}):
            bus = KnowledgeEventBus(root)
            sync = KnowledgeSyncEngine(root)
            self.assertEqual(read_knowledge_events(bus.path), [])
            self.assertEqual(sync.sync()["reason"], "NO_EVENTS")
            self.assertFalse(sync.state.exists())
            payload = {"task_id": "qa:fresh", "status": "EXACT_TITLE_REVIEW_REQUIRED",
                       "reference_only": True, "claim_verified": False,
                       "publication_authorized": False}
            event = bus.publish("CATALOG_REFERENCE_REVIEWED", payload)
            self.assertIsNone(event["previous_event_sha256"])
            self.assertEqual(sync.sync()["processed"], 1)
            self.assertEqual(sync.sync()["last_event_index"], 1)
            reopened = KnowledgeSyncEngine(root)
            self.assertEqual(reopened.sync()["processed"], 0)
            self.assertEqual(reopened.sync()["total_processed"], 1)
            self.assertEqual(read_knowledge_events(bus.path), [event])
            self.assertEqual(json.loads(reopened.catalog_references.read_text())["qa:fresh"], payload)
            self.assertFalse(payload["publication_authorized"])

    def test_chain_and_idempotent_replay(self):
        first=self.bus.publish("UNRELATED_FIXTURE",{"n":1})
        second=self.bus.publish("UNRELATED_FIXTURE",{"n":2})
        self.assertIsNone(first["previous_event_sha256"])
        self.assertEqual(second["previous_event_sha256"],event_digest(first))
        self.assertEqual(self.bus.publish("UNRELATED_FIXTURE",{"n":1}),first)
        self.assertEqual(read_knowledge_events(self.bus.path),[first,second])

    def test_modified_payload_blocks_publisher_and_consumer(self):
        row=self.bus.publish("UNRELATED_FIXTURE",{"n":1})
        row["payload"]["n"]=3
        self.write([row])
        before=self.bus.path.read_bytes()
        with self.assertRaises(ValueError):
            self.bus.publish("UNRELATED_FIXTURE",{"n":2})
        with self.assertRaises(ValueError):
            KnowledgeSyncEngine(Path(self.tmp.name)).sync()
        self.assertEqual(self.bus.path.read_bytes(),before)

    def test_middle_deletion_and_reordering(self):
        rows=[self.bus.publish("UNRELATED_FIXTURE",{"n":i}) for i in range(3)]
        for bad in ([rows[0],rows[2]],list(reversed(rows))):
            self.write(bad)
            with self.assertRaises(ValueError):
                read_knowledge_events(self.bus.path)

    def test_legacy_prefix_preserved_and_linked(self):
        old={"event_id":KnowledgeEventBus.identity("UNRELATED_FIXTURE",{"n":0}),
             "type":"UNRELATED_FIXTURE","payload":{"n":0},"version":"2.4.1"}
        self.write([old])
        new=self.bus.publish("UNRELATED_FIXTURE",{"n":1})
        self.assertEqual(new["previous_event_sha256"],event_digest(old))
        self.assertEqual(read_knowledge_events(self.bus.path),[old,new])
        self.write([{**old,"payload":{"n":99}},new])
        with self.assertRaises(ValueError):
            read_knowledge_events(self.bus.path)

    def test_unchained_append_not_silently_accepted(self):
        row=self.bus.publish("UNRELATED_FIXTURE",{"n":1})
        self.write([row,{"type":"UNRELATED_FIXTURE","payload":{"n":2}}])
        with self.assertRaises(ValueError):
            read_knowledge_events(self.bus.path)

    def test_local_pipeline_recovers_committed_claim_after_event_failure(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        from internet_acquisition_pipeline import run
        from knowledge_promotion_engine import KnowledgePromotionEngine
        from selfqa_feedback_loop import offline

        root=Path(self.tmp.name)
        task={"task_id":"qa:replay","entity_id":"qa:entity","entity":"Fixture",
              "domain":"HISTORY","topic_id":"topic:09","question":"Synthetic QA question"}
        url="https://example.invalid/fixture"
        obs={"source":"Fixture QA","url":url,"locator":"Section 1",
             "value":"Synthetic QA fact"}
        evidence={"status":"VERIFIED","selected":obs,"evidence":[obs],"confidence":0.95}
        collector=SimpleNamespace(collect=lambda *a,**k:{"sources":[],"observations":[obs]})
        validation=SimpleNamespace(validate_observations=lambda rows:{"observations":rows})
        evaluator=SimpleNamespace(assess=lambda *a,**k:evidence)
        settings = SimpleNamespace(environ={"HDVIA_AUTOMATION_STOP": "0"})
        with offline(), patch("research_task_admission.os", settings), patch.dict(
                os.environ, {"HDVIA_TASK_CHECKPOINT_BACKEND":"file","VERCEL":"","VERCEL_ENV":""}), patch(
                "knowledge_promotion_engine.postgres_enabled",return_value=False):
            promoter=KnowledgePromotionEngine(root)
            bus=KnowledgeEventBus(root)
            sync=KnowledgeSyncEngine(root)
            publish=bus.publish
            def interrupt(kind,payload):
                if kind=="KNOWLEDGE_UPDATED":
                    raise OSError("injected interruption after first event")
                return publish(kind,payload)
            with patch.object(bus,"publish",side_effect=interrupt):
                with self.assertRaisesRegex(OSError,"injected interruption"):
                    run(task,collector,validation,evaluator,promoter,bus,sync)
            self.assertEqual(len(promoter.path.read_text().splitlines()),1)
            self.assertEqual(len(read_knowledge_events(bus.path)),1)
            recovered=run(task,collector,validation,evaluator,promoter,bus,sync)
            self.assertEqual(recovered["promotion"]["reason"],"ALREADY_CURRENT")
            self.assertEqual(recovered["sync"]["processed"],2)
            events=read_knowledge_events(bus.path)
            self.assertEqual([r["type"] for r in events],["KNOWLEDGE_VERIFIED","KNOWLEDGE_UPDATED"])
            self.assertEqual(len(promoter.path.read_text().splitlines()),1)
            replay=run(task,collector,validation,evaluator,promoter,bus,sync)
            self.assertEqual(replay["sync"]["processed"],0)
            self.assertEqual(read_knowledge_events(bus.path),events)
            self.assertEqual(len(promoter.path.read_text().splitlines()),1)

    def test_conflicting_legacy_id_rejected(self):
        old={"event_id":KnowledgeEventBus.identity("UNRELATED_FIXTURE",{"n":0}),
             "type":"UNRELATED_FIXTURE","payload":{"n":99}}
        self.write([old])
        with self.assertRaises(ValueError):
            self.bus.publish("UNRELATED_FIXTURE",{"n":0})

if __name__=="__main__":
    unittest.main()
