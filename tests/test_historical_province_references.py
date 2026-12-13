import unittest
from historical_province_references import catalog, reference_leads
from research_brain import ResearchBrain

class HistoricalProvinceReferencesTests(unittest.TestCase):
    def test_complete_and_separate_scope(self):
        rows=catalog()
        self.assertEqual(len(rows),63)
        self.assertEqual(len({r["historical_scope_id"] for r in rows}),63)
        self.assertEqual(len({r["successor_entity_id"] for r in rows}),34)
        self.assertEqual({r["historical_name"] for r in reference_leads("adm:48","HISTORY")},{"Đà Nẵng","Quảng Nam"})
        self.assertEqual({r["historical_name"] for r in reference_leads("adm:68","CULTURE")},{"Lâm Đồng","Đắk Nông","Bình Thuận"})
        self.assertEqual(len(reference_leads("province-pre-2025-06-12:Quảng Nam","HISTORY")),1)
        self.assertEqual(reference_leads("dst:da-nang","HISTORY"),[])
        self.assertEqual(reference_leads("adm:48","WEATHER"),[])
        for r in rows:
            self.assertFalse(r["library_locator_live_verified"])
            self.assertFalse(r["automatic_collection"])
            self.assertFalse(r["verified"])
            self.assertFalse(r["publication_authorized"])
        self.assertTrue(next(r for r in rows if r["historical_name"]=="Quảng Nam")["document_leads"])

    def test_research_brain_routes_historical_references(self):
        task,=ResearchBrain().plan([{"entity_id":"adm:48","entity":"Đà Nẵng","domain":"HISTORY","question":"Lịch sử Đà Nẵng và Quảng Nam"}])
        self.assertEqual(task["historical_province_reference_leads"],reference_leads("adm:48","HISTORY"))

if __name__=="__main__":
    unittest.main()
