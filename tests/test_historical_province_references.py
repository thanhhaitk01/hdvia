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

    def test_preservation_inventory_keeps_scope_and_retrieval_uncertainty(self):
        from historical_province_references import preservation_inventory
        result=preservation_inventory()
        rows=result["tasks"]
        libraries=[r for r in rows if r["priority"]=="P1_LEGACY_LIBRARY_DISCOVERY"]
        self.assertEqual(len(libraries),63)
        self.assertEqual(sum(bool(r["locator_as_listed"]) for r in libraries),56)
        docs=[r for r in rows if r["priority"]=="P0_DOCUMENT_REVIEW"]
        self.assertEqual(len({r["reference_id"] for r in docs}),15)
        self.assertTrue(any(r["retrieval_state"]=="FULL_TEXT_NOT_RETRIEVED" for r in docs))
        self.assertTrue(all(not r["full_text_saved"] and not r["automatic_collection"] for r in rows))
        self.assertEqual(result["full_text_saved"],0)
        self.assertFalse(result["publication_authorized"])

    def test_urgent_handoff_deduplicates_and_preserves_alternative_receipts(self):
        from historical_province_references import urgent_preservation_handoff
        result=urgent_preservation_handoff()
        self.assertEqual(result["task_count"],78)
        self.assertEqual(result["by_priority"],{"P0_DOCUMENT_REVIEW":15,"P1_LEGACY_LIBRARY_DISCOVERY":63})
        rows=result["tasks"]
        self.assertEqual(len({r["reference_id"] for r in rows}),78)
        first=rows[0]
        self.assertEqual(first["priority"],"P0_DOCUMENT_REVIEW")
        self.assertTrue(first["successor_discovery_receipts"])
        q=next(r for r in rows if r["reference_id"]=="quang-nam-da-nang-place-gazetteer")
        self.assertEqual(len(q["historical_scope_ids"]),2)
        self.assertEqual(sum(len(r["successor_discovery_receipts"]) for r in rows),6)
        self.assertTrue(all(not r["source_read_authorized"] and not r["full_text_saved"] for r in rows))
        self.assertEqual(result["full_text_saved"],0)

    def test_added_bibliographic_leads_keep_historical_scope(self):
        from historical_province_references import urgent_preservation_handoff
        rows={r["reference_id"]:r for r in urgent_preservation_handoff()["tasks"]}
        for rid,scope in (("quang-binh-nlv-1926","Quảng Bình"),
                          ("quang-binh-tho-ngoa-gazetteer","Quảng Bình"),
                          ("hai-duong-han-nom-gazetteers","Hải Dương"),
                          ("hai-duong-city-gazetteer-v1","Hải Dương"),
                          ("hai-duong-city-gazetteer-v2","Hải Dương"),
                          ("bac-giang-library-digitization-2023","Bắc Giang")):
            row=rows[rid]
            self.assertEqual(row["historical_scope_ids"],["province-pre-2025-06-12:"+scope])
            self.assertFalse(row["full_text_saved"])
            self.assertFalse(row["publication_authorized"])
            self.assertFalse(row["source_read_authorized"])
            self.assertIn(row["retrieval_state"],{"CATALOGUE_READ_FULL_TEXT_NOT_RETRIEVED",
                                                 "PUBLIC_ARTICLE_READ_NOT_FULL_TEXT_ARCHIVED"})

    def test_manual_fact_receipts_are_historical_and_not_published(self):
        from historical_province_references import preserved_factual_receipts, urgent_preservation_handoff
        data=preserved_factual_receipts()
        self.assertEqual(len(data["records"]),14)
        self.assertEqual(data["full_text_saved"],0)
        self.assertEqual(urgent_preservation_handoff()["manual_fact_receipts"],14)
        for row in data["records"]:
            self.assertTrue(row["source_read"])
            self.assertFalse(row["independent_verification"])
            self.assertFalse(row["publication_authorized"])
            self.assertFalse(row["exact_subject_mapping_verified"])
            self.assertTrue(row["historical_scope_id"].startswith("province-pre-2025-06-12:"))
            self.assertTrue(row["publisher"])
        self.assertEqual(len({r["historical_scope_id"] for r in data["records"]}),5)
        self.assertEqual(len({r["record_id"] for r in data["records"]}),14)
        self.assertEqual(next(r for r in data["records"] if r["record_id"]=="dn-old-cam-le-2010")["facts"]["population"],92824)

    def test_research_brain_routes_historical_references(self):
        task,=ResearchBrain().plan([{"entity_id":"adm:48","entity":"Đà Nẵng","domain":"HISTORY","question":"Lịch sử Đà Nẵng và Quảng Nam"}])
        self.assertEqual(task["historical_province_reference_leads"],reference_leads("adm:48","HISTORY"))

    def test_direct_official_fact_receipts_reach_research_tasks_without_rebinding(self):
        from historical_province_references import factual_research_leads
        task,=ResearchBrain().plan([{"entity_id":"adm:48","entity":"Đà Nẵng",
                    "domain":"HISTORY","question":"Lịch sử vùng đất Đà Nẵng và Quảng Nam"}])
        rows=task["official_historical_fact_receipts"]
        self.assertEqual(len(rows),9)
        self.assertEqual(rows,factual_research_leads("adm:48","HISTORY"))
        self.assertEqual({r["historical_scope_id"] for r in rows},
                         {"province-pre-2025-06-12:Đà Nẵng","province-pre-2025-06-12:Quảng Nam"})
        self.assertTrue(all(r["source_read"] and not r["publication_authorized"]
                        and not r["exact_subject_mapping_verified"]
                        and not r["current_operation_verified"] for r in rows))
        old=factual_research_leads("province-pre-2025-06-12:Quảng Nam","HISTORY")
        self.assertEqual(len(old),5)
        self.assertTrue(all(r["scope_relation"]=="EXACT_HISTORICAL_PROVINCE_CONTAINER" for r in old))
        self.assertEqual(factual_research_leads("dst:hoi-an","HISTORY"),[])
        self.assertEqual(factual_research_leads("adm:48","CURRENT"),[])
        self.assertEqual(factual_research_leads("adm:48","WEATHER"),[])
        rows[0]["facts"].clear()
        self.assertTrue(factual_research_leads("adm:48","HISTORY")[0]["facts"])

if __name__=="__main__":
    unittest.main()
