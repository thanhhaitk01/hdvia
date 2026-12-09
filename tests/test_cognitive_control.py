import unittest
from cognitive_control import plan, review, validate_model_plan, attach

class CognitiveControlTests(unittest.TestCase):
    def test_compound_request_keeps_both_dimensions(self):
        p = plan("Thời tiết và khoảng cách ngày 2", "WEATHER", ["ROUTE", "WEATHER"], [{"name": "Huế"}])
        self.assertEqual(p["day_refs"], [2])
        a = review(p, {"weather": {"Huế": {}}, "places": [{"name": "Huế"}], "answer": "Dự báo"})
        self.assertEqual(a["coverage_present"], ["weather"])
        self.assertEqual(a["coverage_unknown"], ["route"])
        self.assertFalse(a["verified_truth"])

    def test_unknown_not_verified(self):
        p = plan("Lịch sử Huế", "HISTORY", [], [{"name": "Huế"}])
        a = review(p, {"answer": "Chưa có đủ thông tin", "data_status": "CANDIDATE",
                       "knowledge_evidence": [{"status": "CANDIDATE", "source": "web", "fact": "x", "claim_key": "HISTORY"}]})
        self.assertEqual(a["status"], "NEEDS_REVIEW")
        self.assertEqual(a["missing_subject_count"], 1)

    def test_verified_evidence_coverage_not_truth(self):
        p = plan("Lịch sử Huế", "HISTORY", [], [{"name": "Huế"}])
        a = review(p, {"answer": "Thông tin", "places": [{"name": "Huế"}],
                       "knowledge_evidence": [{"status": "VERIFIED", "source": "catalog", "fact": "x", "claim_key": "HISTORY"}]})
        self.assertEqual(a["status"], "COVERAGE_PRESENT")
        self.assertFalse(a["verified_truth"])

    def test_model_cannot_add_tools_or_dimensions(self):
        p = plan("Huế", "HISTORY", ["FOOD"], [])
        self.assertIsNone(validate_model_plan({"order": ["history", "price"], "clarify": False}, p))
        self.assertIsNone(validate_model_plan({"order": ["history", "food"], "clarify": False, "tool": "write"}, p))
        self.assertEqual(validate_model_plan('{"order":["food","history"],"clarify":false}', p)["status"], "ADVISORY_ONLY")

    def test_attach_does_not_mutate_answer(self):
        result = {"answer": "Giữ nguyên", "days": [{"day": 1}]}
        cns = attach({}, "Tour 1 ngày", "ITINERARY", [], [], result)
        self.assertEqual(result["answer"], "Giữ nguyên")
        self.assertEqual(cns["cognitive_control"]["provider_calls"], 0)

if __name__ == "__main__":
    unittest.main()
