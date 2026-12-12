import unittest
from open_data_reference_extract import reference_extract_for_task, reference_extract_status
from research_brain import ResearchBrain
from selfqa_feedback_loop import offline


class OpenDataReferenceExtractTest(unittest.TestCase):
    def test_actual_retained_extract_is_scoped_and_not_published(self):
        with offline():
            self.assertEqual(reference_extract_status(), {
                "records": 3, "media_leads": 5, "additional_external_calls": 0,
                "verified_claims": 0, "published": 0})
            for eid, qid, revision in (
                    ("Q1091054", "Q1091054", 2485662348),
                    ("dst:my-son", "Q391406", 2491549625),
                    ("Q10810560", "Q10810560", 2487179542)):
                q = {"entity_id": eid, "entity": "QA public place", "domain": "MEDIA",
                     "question": "Ảnh đại diện"}
                row, = ResearchBrain().plan([q])[0]["open_data_reference_extract"]
                self.assertEqual((row["qid"], row["revision"]), (qid, revision))
                self.assertEqual(row["license"], "CC0")
                self.assertTrue(all(row[key] is False for key in (
                    "identity_verified", "pixel_verified", "latest_verified",
                    "claim_verified", "publication_authorized")))
                self.assertEqual(row["additional_external_calls"], 0)
            for eid in ("dst:hue", "dst:hoi-an", "unresolved"):
                self.assertEqual(reference_extract_for_task({"entity_id": eid, "domain": "MEDIA"}), [])
            self.assertEqual(reference_extract_for_task({"entity_id": "Q1091054", "domain": "MEDIA",
                            "identity_resolution_status": "HOLD_AMBIGUOUS"}), [])
            self.assertEqual(reference_extract_for_task({"entity_id": "Q1091054", "domain": "WEATHER"}), [])
            print("OPEN_DATA_REFERENCE_EXTRACT 3 retained source records; 5 held media leads; no publication")

if __name__ == "__main__":
    unittest.main()
