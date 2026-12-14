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

    def test_conflicting_legacy_id_rejected(self):
        old={"event_id":KnowledgeEventBus.identity("UNRELATED_FIXTURE",{"n":0}),
             "type":"UNRELATED_FIXTURE","payload":{"n":99}}
        self.write([old])
        with self.assertRaises(ValueError):
            self.bus.publish("UNRELATED_FIXTURE",{"n":0})

if __name__=="__main__":
    unittest.main()
