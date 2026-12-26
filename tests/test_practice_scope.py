"""Synthetic receipts for the read-only national practice reconciliation."""
import json
import sqlite3
import unittest
from unittest.mock import patch


class PracticeScope(unittest.TestCase):
    def audit(self, **changes):
        from admin_operations import _practice_summary
        from practice_verification import reconcile
        sha = "f" * 40
        url = "https://example.invalid/fact"
        candidate = dict(origin="national_practice", entity_id="dst:hue", topic_id="topic:09",
                         claim_id="qa:hue", retest=dict(state="ONLINE_VERIFIED", sha=sha,
                                                         revision=1, source_urls=[url]))
        candidate.update(changes)
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE knowledge_candidates(id,job_id,status,question,payload_json)")
        db.execute("INSERT INTO knowledge_candidates VALUES(7,NULL,'APPROVED','Q',?)",
                   (json.dumps(candidate),))
        evidence = []
        try:
            summary = _practice_summary(db, "sqlite", evidence)
        finally:
            db.close()
        row = dict(knowledge_id="qa:hue", question="Q", entity_id="dst:hue",
                   topic_id="topic:09", revision=1, origin_candidate_ids=[7],
                   publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION")
        with patch("knowledge_claims.has_public_evidence", return_value=True), \
                patch("knowledge_claims.claim_source_urls", return_value=[url]):
            result = reconcile(evidence, [row], sha)
        self.assertNotIn("dst:hue", json.dumps(summary))
        self.assertNotIn("topic:09", json.dumps(summary))
        return result

    def test_exact_scope(self):
        self.assertEqual(self.audit(), {"CONFIRMED": 1})

    def test_wrong_entity(self):
        self.assertEqual(self.audit(entity_id="dst:ha-noi"), {"CHECK_SCOPE": 1})

    def test_wrong_topic(self):
        self.assertEqual(self.audit(topic_id="topic:09/other"), {"CHECK_SCOPE": 1})

    def test_missing_scope(self):
        self.assertEqual(self.audit(entity_id=None), {"CHECK_SCOPE": 1})
        self.assertEqual(self.audit(topic_id=None), {"CHECK_SCOPE": 1})
