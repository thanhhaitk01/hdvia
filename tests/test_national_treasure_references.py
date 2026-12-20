import unittest
from national_treasure_references import coverage_report,reference_leads
from research_brain import ResearchBrain

class NationalTreasureReferencesTests(unittest.TestCase):
    def test_custody_is_not_origin_and_date_precedence(self):
        self.assertEqual(coverage_report()["treasure_receipts"],29)
        self.assertEqual(coverage_report()["source_date_conflicts_resolved"],1)
        rows=reference_leads("adm:48","CULTURE")
        tara=next(r for r in rows if r["subject"]=="Tượng Bồ tát Tara")
        self.assertEqual(tara["decision_date"],"2012-10-01")
        self.assertFalse(tara["origin_verified"])
        self.assertFalse(tara["current_custody_verified"])
        self.assertFalse(tara["publication_authorized"])
        self.assertEqual(reference_leads("dst:da-nang","CULTURE"),[])
        self.assertEqual(reference_leads("adm:48","WEATHER"),[])

    def test_research_integration(self):
        task,=ResearchBrain().plan([{"entity_id":"adm:48","entity":"Đà Nẵng","domain":"CULTURE","question":"Bảo vật văn hóa"}])
        self.assertEqual(task["national_treasure_custody_receipts"],reference_leads("adm:48","CULTURE"))
        from historical_province_references import urgent_preservation_handoff
        self.assertEqual(urgent_preservation_handoff()["national_treasure_coverage"],coverage_report())

if __name__=="__main__":
    unittest.main()
