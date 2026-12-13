import unittest

from source_registry import get_source, public_reference_leads, allowed_for_auto


class SourceRegistryGovernanceTests(unittest.TestCase):
    def test_khamphadisan_is_manual_review_and_name_only(self):
        source = get_source("khamphadisan")
        self.assertEqual(source["policy"], "MANUAL_REVIEW_ONLY")
        self.assertEqual(source["ingest_mode"], "name_only")
        self.assertEqual(set(source["data_types"]), {"tourism", "poi"})
        self.assertNotIn("metadata_and_compact_summary", source.values())

    def test_service_directories_are_scoped_review_only_research_leads(self):
        from source_registry import service_reference_leads
        from research_brain import ResearchBrain
        dn=service_reference_leads("dst:da-nang")
        ha=service_reference_leads("dst:hoi-an")
        hue=service_reference_leads("dst:hue")
        self.assertEqual(len(dn),5)
        self.assertEqual({r["reference_id"] for r in dn},{r["reference_id"] for r in ha})
        self.assertNotIn("danang-accommodation",{r["reference_id"] for r in hue})
        self.assertIn("hue-accommodation",{r["reference_id"] for r in hue})
        self.assertEqual(len(service_reference_leads("dst:ha-noi")),4)
        self.assertEqual(service_reference_leads(None),[])
        self.assertEqual(service_reference_leads("dst:da-nang","HISTORY"),[])
        for lead in dn+hue:
            for field in ("operation_verified","rating_current_verified","automatic_collection","publication_authorized"):
                self.assertFalse(lead[field])
            self.assertTrue(lead["scope_filter_required"])
        accommodation=service_reference_leads("dst:da-nang","ACCOMMODATION")
        self.assertTrue(all(r["category"]=="ACCOMMODATION" for r in accommodation))
        task,=ResearchBrain().plan([{"question_id":"qa:services","entity_id":"dst:da-nang",
            "entity":"Đà Nẵng","domain":"SERVICE","question":"Dịch vụ nào đang hoạt động?"}])
        self.assertEqual(task["service_reference_leads"],dn)
        self.assertFalse(task["curator_approved_for_publication"])

    def test_public_reference_leads_are_scoped_not_executable(self):
        from universal_connector_manager import UniversalConnectorManager
        from source_research_engine import SourceResearchEngine
        expected = {
            "SERVICE": "vietnam_tourism_database",
            "HISTORY": "vietnam_heritage_database",
            "ECONOMY": "vietnam_statistics_yearbooks",
            "SAFETY": "vietnam_official_weather_bulletins",
            "CULTURE": "unesco_world_heritage_list",
        }
        manager = UniversalConnectorManager(SourceResearchEngine())
        for domain, sid in expected.items():
            leads = {row["source_id"]: row for row in public_reference_leads(domain)}
            self.assertIn(sid, leads)
            lead = leads[sid]
            self.assertEqual(lead["status"], "REVIEW_REQUIRED")
            self.assertFalse(lead["verified"])
            self.assertFalse(lead["automatic_collection"])
            self.assertFalse(allowed_for_auto(sid))
            self.assertFalse(manager.can_collect(sid))
            self.assertTrue(all(url.startswith("https://") for url in lead["urls"]))
        self.assertNotIn("vietnam_statistics_yearbooks",
                         {r["source_id"] for r in public_reference_leads("MEDIA")})


if __name__ == "__main__":
    unittest.main()
