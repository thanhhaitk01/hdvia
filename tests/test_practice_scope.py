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
        db.execute("CREATE TABLE knowledge_update_jobs(id INTEGER PRIMARY KEY, question TEXT, last_error TEXT)")
        db.execute("CREATE TABLE knowledge_candidates(id,job_id,status,question,payload_json,created_at,updated_at)")
        db.execute("INSERT INTO knowledge_candidates(id,job_id,status,question,payload_json) VALUES(7,NULL,'APPROVED','Q',?)",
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



def test_practice_job_trace_requires_existing_job_with_exact_question():
    from admin_operations import _practice_summary

    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE knowledge_update_jobs(id INTEGER PRIMARY KEY, question TEXT, last_error TEXT)")
        db.execute("CREATE TABLE knowledge_candidates(id, job_id, status, question, payload_json, created_at, updated_at)")
        db.executemany("INSERT INTO knowledge_update_jobs(id,question) VALUES (?, ?)", [(1, "Câu gốc"), (2, "Câu gốc?")])
        db.executemany("INSERT INTO knowledge_candidates(id,job_id,status,question,payload_json) VALUES (?, ?, 'CANDIDATE', 'Câu gốc', ?)",
                       [(i, job_id, '{"origin":"national_practice"}')
                        for i, job_id in enumerate((1, 2, 3, None), 1)])
        records = []
        summary = _practice_summary(db, "sqlite", records=records)
    assert summary["unlinked"] == 1
    assert summary["job_trace"] == {"LINKED": 1, "CHECK_JOB": 2, "NO_JOB": 1}
    assert [(row["job_id"], row["job_trace"]) for _, row in records] == [
        (None, "NO_JOB"), (3, "CHECK_JOB"), (2, "CHECK_JOB"), (1, "LINKED"),
    ]
