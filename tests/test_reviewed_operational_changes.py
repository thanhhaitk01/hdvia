import unittest
from datetime import date
from reviewed_operational_changes import research_references,recent_change_references
from research_brain import ResearchBrain
from selfqa_feedback_loop import offline

class OperationalChangeReferenceTests(unittest.TestCase):
    def test_dated_source_receipt_is_not_live_operation(self):
        day=date(2026,12,13)
        row,=research_references("dst:da-nang","CURRENT",today=day)
        self.assertEqual(row["event_date"],"2026-12-01")
        self.assertEqual(len(row["source_urls"]),2)
        self.assertFalse(row["current_operation_verified"])
        self.assertFalse(row["independence_verified"])
        self.assertFalse(row["publication_authorized"])
        self.assertEqual(research_references("dst:hoi-an","CURRENT",today=day),[])
        self.assertEqual(research_references("dst:da-nang","CURRENT",today=date(2026,12,12)),[])
        with offline():
            task,=ResearchBrain().plan([{"entity_id":"dst:da-nang","entity":"Đà Nẵng",
                   "domain":"CURRENT","question":"Thông tin mới về Đà Nẵng"}])
        self.assertIn("operational_change_references",task)
        self.assertFalse(task["curator_approved_for_publication"])

    def test_generic_change_not_specific_flight_or_other_place(self):
        day=date(2026,12,13)
        for q in ("Đà Nẵng có gì mới?", "Thông tin nào về Đà Nẵng đã thay đổi gần đây và cần xác minh lại?"):
            self.assertTrue(recent_change_references(q,"dst:da-nang",today=day))
        for q in ("Hôm nay chuyến bay Đà Nẵng có hoạt động không?", "Khách sạn Đà Nẵng có gì mới?", "Hội An có gì mới?"):
            self.assertEqual(recent_change_references(q,"dst:da-nang",today=day),[])
        self.assertEqual(recent_change_references("Đà Nẵng có gì mới?","dst:da-nang",today=date(2027,1,2)),[])

if __name__=="__main__":
    unittest.main()
