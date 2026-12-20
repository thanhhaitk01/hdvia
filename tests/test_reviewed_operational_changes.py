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

    def test_amending_legislation_is_scoped_held_and_not_a_live_price(self):
        day=date(2026,12,14)
        for eid,amount,unit in (
            ("dst:hoi-an",20000,"PER_PERSON_PER_CULTURAL_WORK"),
            ("rec:a88e364283ff0feb5bd6",20000,"PER_PERSON_PER_CULTURAL_WORK"),
            ("dst:my-son",40000,"PER_PERSON_PER_VISIT")):
            row,=research_references(eid,"PRICE",today=day)
            self.assertEqual(row["observed_rate_vnd"],amount)
            self.assertEqual(row["rate_unit"],unit)
            self.assertEqual(row["amends"],"02/2026/NQ-HĐND")
            self.assertEqual(row["effective_from"],"2026-08-10")
            self.assertFalse(row["primary_full_text_retrieved"])
            self.assertTrue(row["signed_copy_reviewed"])
            self.assertIn(row["signed_copy_url"],row["source_urls"])
            self.assertFalse(row["publication_authorized"])
            self.assertFalse(row["current_operation_verified"])
            self.assertTrue(row["requires_current_operator_check"])
            self.assertEqual(research_references(eid,"PRICE",today=date(2026,12,13)),[])
        self.assertEqual(research_references("dst:da-nang","PRICE",today=day),[])
        self.assertEqual(recent_change_references("Hội An có gì mới?","dst:hoi-an",today=day),[])
        with offline():
            task,=ResearchBrain().plan([{"entity_id":"dst:hoi-an","entity":"Hội An",
                 "domain":"SERVICE","question":"Dịch vụ và phí tham quan phố cổ Hội An"}])
        self.assertTrue(any(r["legal_reference"]=="98/2026/NQ-HĐND"
                            for r in task["operational_change_references"]))
        self.assertFalse(task["curator_approved_for_publication"])
        with offline():
            task,=ResearchBrain().plan([{"entity_id":"dst:my-son","entity":"Mỹ Sơn",
                 "domain":"PRICE","question":"Giá vé tham quan Mỹ Sơn hiện nay?"}])
        row,=task["operational_change_references"]
        self.assertEqual(row["observed_rate_vnd"],40000)
        self.assertTrue(row["signed_copy_reviewed"])
        self.assertFalse(row["current_operation_verified"])
        self.assertFalse(row["publication_authorized"])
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
