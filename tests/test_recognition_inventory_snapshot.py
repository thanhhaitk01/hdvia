"""Recognition inventory must not open a database connection per name."""
import unittest
from unittest.mock import patch

import knowledge_layer as knowledge
from scripts import audit_recognition_knowledge as audit


class RecognitionInventorySnapshotTests(unittest.TestCase):
    def test_single_committed_view_and_fresh_next_inventory(self):
        places = {
            "a": {"name": "A", "province": "P", "kind": "destination"},
            "b": {"name": "B", "province": "P", "kind": "destination"},
            "c": {"name": "C", "province": "P", "kind": "landmark"},
        }
        # Snapshot payloads are real JSON bytes, not opaque revision tokens:
        # time-aware cache indexing now reads the frozen snapshot up front.
        snapshots = [(b'{"knowledge_id":"qa:first","status":"REVOKED"}',),
                     (b'{"knowledge_id":"qa:second","status":"REVOKED"}',)]
        with patch.object(audit, "RECOGNIZED_PLACES", places), \
                patch.object(audit, "DESTINATIONS", []), \
                patch("production_knowledge_reader.production_read_enabled", return_value=False), \
                patch.object(knowledge, "postgres_enabled", return_value=True), \
                patch.object(knowledge, "configured_postgres") as ledger, \
                patch.object(knowledge, "_exact_place_claims", return_value=()) as lookup:
            ledger.return_value.snapshot.side_effect = snapshots
            for expected, revision in enumerate(snapshots, 1):
                result = audit.inventory()
                self.assertEqual(result["counts"]["identities"], 3)
                self.assertEqual(len(result["gaps"]), 3)
                self.assertEqual(ledger.return_value.snapshot.call_count, expected)
                self.assertEqual(lookup.call_count, expected * 3)
                for call in lookup.call_args_list[-3:]:
                    self.assertEqual(call.args[1][1], (None, revision))
                self.assertIsNone(knowledge._request_ledger.get())

    def test_scope_released_when_inventory_fails(self):
        with patch.object(audit, "_inventory", side_effect=RuntimeError("test failure")):
            with self.assertRaisesRegex(RuntimeError, "test failure"):
                audit.inventory()
        self.assertIsNone(knowledge._request_ledger.get())


if __name__ == "__main__":
    unittest.main()
