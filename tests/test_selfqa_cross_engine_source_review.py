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

    def test_free_reference_policy_excludes_credentials_and_conditional_services(self):
        from source_registry import free_reference_access
        for source in ("wikipedia", "wikimedia_vi", "wikidata", "wikimedia_commons", "wikivoyage"):
            self.assertEqual(free_reference_access(source), "FREE_REFERENCE_CANDIDATE")
        for source in ("google_cse", "opentripmap", "geonames"):
            self.assertEqual(free_reference_access(source), "HOLD_CREDENTIAL_OR_BILLING_REVIEW")
        for source in ("open_meteo", "open_meteo_geocoding", "open_meteo_marine"):
            self.assertEqual(free_reference_access(source), "HOLD_COMMERCIAL_USE_TERMS")
        self.assertEqual(free_reference_access("unknown"), "HOLD_UNKNOWN_SOURCE_TERMS")
        self.assertEqual(free_reference_access("vietnam_tourism_database"), "HOLD_SOURCE_ACCESS_TERMS")

    def test_changed_endpoint_cannot_inherit_free_reference_classification(self):
        from source_registry import SOURCES, free_reference_access
        with patch.dict(SOURCES, {"wikipedia": {**SOURCES["wikipedia"],
                          "base_url": "https://example.invalid/paid"}}):
            self.assertNotEqual(free_reference_access("wikipedia"), "FREE_REFERENCE_CANDIDATE")


if __name__ == "__main__":
    unittest.main()
