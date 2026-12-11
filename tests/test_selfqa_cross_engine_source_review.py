import unittest
from unittest.mock import patch
from selfqa_feedback_loop import offline
from qa.selfqa_cross_engine_source_review import exact_scope, review

class CrossEngineSourceReviewTests(unittest.TestCase):
    def test_ambiguous_or_mismatched_scope_is_held(self):
        with offline():
            self.assertEqual(exact_scope("Lịch sử Hội An", "Hội An"), "dst:hoi-an")
            self.assertIsNone(exact_scope("Lịch sử Hội An", "Huế"))
            self.assertIsNone(exact_scope("So sánh Hội An và Huế", "Hội An"))
            with patch("knowledge_recognition.recognize", return_value={
                    "entities": [{"name": "Hội An", "entity_id": "dst:hoi-an",
                                  "is_geographic": True, "recognition_status": "PENDING_OFFICIAL_RECONCILIATION"}]}):
                self.assertIsNone(exact_scope("Lịch sử Hội An", "Hội An"))

    def test_tampered_handoff_rejected_before_parsing(self):
        with offline(), self.assertRaisesRegex(ValueError, "Handoff digest mismatch"):
            review(b"{}", b"{}", b"{}", target="a"*40, expected_handoff_sha="b"*64)

if __name__ == "__main__":
    unittest.main()
