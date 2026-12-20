import unittest
from national_heritage_designations import coverage_report, reference_leads
from research_brain import ResearchBrain

class NationalHeritageDesignationTests(unittest.TestCase):
    def test_complete_scope_not_complete_knowledge(self):
        self.assertEqual(coverage_report(),{"designation_receipts":61,"historical_scope_count":63,
                         "successor_scope_count":34,"full_text_saved":0,"publication_authorized":False})
        rows=reference_leads("adm:48","CULTURE")
        self.assertTrue(any(r["subject"]=="Nghề điêu khắc đá mỹ nghệ Non Nước" for r in rows))
        self.assertTrue(any(r["subject"]=="Đô thị cổ Hội An" for r in rows))
        self.assertTrue(all(not r["publication_authorized"] for r in rows))
        self.assertEqual(reference_leads("adm:48","WEATHER"),[])
        self.assertEqual(reference_leads("dst:da-nang","CULTURE"),[])

    def test_multi_province_designation_not_duplicated(self):
        rows=reference_leads("adm:86","CULTURE")
        southern=[r for r in rows if r["subject"]=="Đờn ca tài tử Nam Bộ"]
        self.assertEqual(len(southern),1)
        self.assertEqual(len(southern[0]["historical_scope_ids"]),21)
        self.assertEqual(len({r["record_id"] for r in rows}),len(rows))

    def test_research_and_preservation_integration(self):
        from historical_province_references import urgent_preservation_handoff
        task,=ResearchBrain().plan([{"entity_id":"adm:48","entity":"Đà Nẵng","domain":"HISTORY","question":"Di sản lịch sử Đà Nẵng"}])
        self.assertEqual(task["national_heritage_designation_receipts"],reference_leads("adm:48","HISTORY"))
        self.assertEqual(urgent_preservation_handoff()["national_designation_coverage"],coverage_report())

if __name__=="__main__":
    unittest.main()
