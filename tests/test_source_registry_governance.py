import unittest

from source_registry import get_source, public_reference_leads, allowed_for_auto


def test_blocked_or_unreviewed_registry_endpoint_cannot_route_or_count(monkeypatch):
    from source_independence_engine import SourceIndependenceEngine
    from source_intake_contract import route_candidates
    from source_registry import SOURCES, free_reference_access

    task = {"domain": "HISTORY", "review_lane": True,
            "review_source_allowlist": ["wikipedia"]}
    source = SOURCES["wikipedia"]
    cases = (
        {"base_url": "https://www.booking.com/"},
        {"base_url": "https://www.booking.com./"},
        {"base_url": "http://vi.wikipedia.org/w/api.php"},
        {"base_url": "https://vi.wikipedia.org/w/api.php?"},
        {"access_class": "PUBLIC_READ_REVIEW_REQUIRED"},
    )
    for change in cases:
        monkeypatch.setitem(SOURCES, "wikipedia", {**source, **change})
        assert not allowed_for_auto("wikipedia")
        assert free_reference_access("wikipedia") == "HOLD_SOURCE_ACCESS_TERMS"
        assert SourceIndependenceEngine().automatic_family("wikipedia") == ""
        ordered, skipped = route_candidates(task, can_collect=lambda key: key == "wikipedia")
        assert ordered == []
        assert skipped == [{"source": "wikipedia", "reason": "SOURCE_POLICY_HOLD"}]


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

    def test_national_provincial_directory_has_all_34_exact_codes(self):
        from source_registry import national_provincial_reference_catalog, national_provincial_reference_leads
        from research_brain import ResearchBrain
        rows=national_provincial_reference_catalog()
        self.assertEqual(len(rows),34)
        self.assertEqual(len({r["url"] for r in rows}),34)
        self.assertEqual({r["province_code"] for r in rows},
            set("01 04 08 11 12 14 15 19 20 22 24 25 31 33 37 38 40 42 44 46 48 51 52 56 66 68 75 79 80 82 86 91 92 96".split()))
        for row in rows:
            self.assertTrue(row["discovery_preapproved"])
            self.assertFalse(row["automatic_collection"])
            self.assertFalse(row["verified"])
            self.assertFalse(row["publication_authorized"])
        leads=national_provincial_reference_leads("adm:48","HISTORY")
        self.assertEqual(len(leads),1)
        self.assertEqual(leads[0]["url"],"https://chinhphu.vn/thong-tin-tinh-thanh?city=1345")
        self.assertEqual(national_provincial_reference_leads("dst:da-nang","HISTORY"),[])
        self.assertEqual(national_provincial_reference_leads("adm:48","WEATHER"),[])
        task,=ResearchBrain().plan([{"entity_id":"adm:48","entity":"Đà Nẵng","domain":"HISTORY","question":"Lịch sử Đà Nẵng"}])
        self.assertEqual(task["national_provincial_reference_leads"],leads)
        for sid in ("vn_government_province_directory","vn_nso_admin_history","vn_cmap_cultural_map","vn_moit_locality_directory"):
            self.assertFalse(allowed_for_auto(sid))

    def test_official_history_sources_and_exact_local_scope(self):
        from source_registry import local_heritage_reference_catalog, local_heritage_reference_leads
        from research_brain import ResearchBrain
        ids={r["source_id"] for r in public_reference_leads("HISTORY")}
        self.assertTrue({"vn_state_archives","vn_national_history_museum","vn_hannom_library",
                         "vn_institute_history","vn_designated_monuments"}<=ids)
        for sid in ("vn_state_archives","vn_vietphap_archives","vn_hannom_library","vn_intangible_heritage_inventory"):
            self.assertFalse(allowed_for_auto(sid))
        self.assertEqual(get_source("vn_state_archives")["source_family"],
                         get_source("vn_vietphap_archives")["source_family"])
        catalog=local_heritage_reference_catalog()
        self.assertEqual(len(catalog),7)
        self.assertEqual(sum(r["status"]=="HOLD_EXACT_ENTITY_MAPPING" for r in catalog),2)
        rows=local_heritage_reference_leads("dst:hoi-an","HISTORY")
        self.assertEqual([r["reference_id"] for r in rows],["hoi-an-research"])
        self.assertEqual(local_heritage_reference_leads("dst:hoi-an","WEATHER"),[])
        self.assertEqual(local_heritage_reference_leads("dst:ha-noi","HISTORY"),[])
        for row in catalog:
            self.assertFalse(row["automatic_collection"])
            self.assertFalse(row["verified"])
            self.assertFalse(row["publication_authorized"])
        task,=ResearchBrain().plan([{"entity_id":"dst:hoi-an","entity":"Hội An",
                                   "domain":"HISTORY","question":"Lịch sử Hội An"}])
        self.assertEqual(task["local_heritage_reference_leads"],rows)

    def test_primary_authority_family_and_reference_review_diversity(self):
        from source_independence_engine import SourceIndependenceEngine
        from source_registry import alternative_reference_plan
        engine=SourceIndependenceEngine()
        self.assertEqual(engine.family("vn_state_archives"),engine.family("vn_vietphap_archives"))
        self.assertEqual(engine.family("vn_national_library"),engine.family("vn_hannom_library"))
        self.assertEqual(engine.automatic_family("vn_state_archives"),"")
        plan=alternative_reference_plan({"domain":"HISTORY","entity_id":"adm:48"})
        combined=plan["reference_candidates"]+plan["remaining_reference_candidates"]
        self.assertEqual(len(combined),plan["reference_candidate_total"])
        families=[engine.family(r["source_id"]) for r in combined]
        distinct=len(set(families))
        self.assertEqual(len(set(families[:distinct])),distinct)
        self.assertTrue(all(not r["automatic_collection"] and not r["verified"] for r in combined))
        self.assertFalse(plan["publication_authorized"])

    def test_exact_craft_reference_expansion_is_not_economic_access_grant(self):
        from source_registry import alternative_reference_plan
        def ids(plan):
            return {r["source_id"] for r in plan["reference_candidates"]+plan["remaining_reference_candidates"]}
        task={"domain":"ECONOMY","entity_id":"adm:48"}
        ordinary=alternative_reference_plan(task)
        craft=alternative_reference_plan({**task,"topic_id":"topic:25"})
        self.assertNotIn("vietnam_heritage_database",ids(ordinary))
        self.assertIn("vietnam_heritage_database",ids(craft))
        self.assertTrue(ids(ordinary)<=ids(craft))
        self.assertFalse(craft["publication_authorized"])
        self.assertEqual(craft["external_calls"],0)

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
