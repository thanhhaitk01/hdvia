"""Offline claim fidelity signals; no automated semantic approval."""
import unittest
from language_core import review_generated

def review(before, after):
    return review_generated([{"id":"qa:a","text":after}],{"qa:a":before})

def flags(result):
    return result["review_findings"][0]["flags"]

class DraftFidelityTests(unittest.TestCase):
    def test_changed_year(self):
        r=review("Công trình hình thành năm 1900.","Công trình hình thành năm 1901.")
        self.assertIn("REVIEW_NUMBER_OR_DATE_CHANGE",flags(r))
        self.assertEqual(r["state"],"HOLD_SEMANTIC_REVIEW")
    def test_same_number_changed_unit(self):
        r=review("Tuyến dài 5 km.","Tuyến dài 5 m.")
        self.assertIn("REVIEW_QUANTITY_UNIT_CHANGE",flags(r))
        self.assertNotIn("REVIEW_NUMBER_OR_DATE_CHANGE",flags(r))
    def test_changed_decimal_or_sign(self):
        for before,after in (("Nhiệt độ -2°C.","Nhiệt độ 2°C."),
                             ("Diện tích 1,5 ha.","Diện tích 15 ha.")):
            self.assertIn("REVIEW_NUMBER_OR_DATE_CHANGE",flags(review(before,after)))
    def test_changed_polarity(self):
        self.assertIn("REVIEW_POLARITY_CHANGE",flags(review("Chưa xác minh.","Đã xác minh.")))
    def test_changed_legend_or_uncertainty(self):
        self.assertIn("REVIEW_UNCERTAINTY_OR_LEGEND_CHANGE",flags(review("Theo truyền thuyết, đây là nơi xảy ra sự kiện.","Đây là nơi xảy ra sự kiện.")))
    def test_unflagged_paraphrase_still_held(self):
        r=review("Điểm A thuộc địa phương B.","Điểm B thuộc địa phương A.")
        self.assertEqual(flags(r),[])
        self.assertEqual(r["state"],"HOLD_SEMANTIC_REVIEW")
        self.assertFalse(r["semantic_verified"])
        self.assertFalse(r["publication_authorized"])
    def test_exact_content_only(self):
        r=review("Dữ kiện mẫu năm 1900.","Dữ kiện  mẫu năm 1900.")
        self.assertEqual(r["state"],"EXACT_FACTS_ONLY")
        self.assertEqual(r["review_findings"],[])
        self.assertFalse(r["semantic_verified"])
    def test_per_claim_not_cross_claim(self):
        r=review_generated([{"id":"a","text":"Năm 1901"},{"id":"b","text":"Năm 1900"}],
                           {"a":"Năm 1900","b":"Năm 1901"})
        self.assertEqual({x["id"] for x in r["review_findings"]},{"a","b"})
        self.assertTrue(all("REVIEW_NUMBER_OR_DATE_CHANGE" in x["flags"] for x in r["review_findings"]))
if __name__=="__main__":
    unittest.main()
