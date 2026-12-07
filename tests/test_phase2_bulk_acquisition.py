import unittest
from scripts.phase2_bulk_acquisition import build_plan,build_current_handoff,read,ROOT

class Phase2BulkAcquisitionTests(unittest.TestCase):
    def test_full_gap_plan_unique_and_candidate_only(self):
        plan=build_plan(coverage_path="data/qa/phase2_coverage_v3.json")
        tasks=plan["tasks"]
        matrix=read(ROOT,"data/qa/phase2_coverage_v3.json")["records"]
        expected={(r["entity_id"],r["topic_id"]) for r in matrix if r["state"]=="NEEDS_SOURCE_RESEARCH"}
        self.assertEqual(len(tasks),1160)
        self.assertEqual({(t["entity_id"],t["topic_id"]) for t in tasks},expected)
        self.assertEqual(len({t["task_id"] for t in tasks}),len(tasks))
        self.assertEqual(plan["verified_cells_added"],0)
        self.assertTrue(all(t["publication_authorized"] is False and t["source_bundle_ids"] for t in tasks))
        self.assertEqual(plan["candidate_reference_cells"]+plan["unresolved_cells"],len(tasks))
    def test_historical_candidate_mapping_and_no_publication(self):
        snapshot=read(ROOT,"data/qa/phase2_heritage_candidates.json")
        seed=read(ROOT,"data/warehouse/typed_knowledge_seed_v3.json")["records"]
        self.assertEqual(snapshot["summary"]["parsed_unique_rows"],len(snapshot["records"]))
        self.assertGreater(len(snapshot["records"]),380)
        self.assertTrue(all(r["review_status"]=="CANDIDATE_REVIEW" and not r["publication_authorized"] for r in snapshot["records"]))
        self.assertGreaterEqual(len(seed),240)
        self.assertEqual(build_plan(coverage_path="data/qa/phase2_coverage_v3.json")["candidate_reference_cells"],snapshot["summary"]["missing_pairs_with_candidate_refs"])
        self.assertTrue(any(p["entity_id"]=="adm:46" and p["historical_province"]=="thừa thiên huế" for r in snapshot["records"] for p in r["province_links"]))

    def test_current_plan_excludes_reconciled_cells(self):
        plan=build_plan()
        report=read(ROOT,"data/qa/phase2_coverage_v11.json")
        self.assertEqual(plan["total_tasks"],890)
        self.assertEqual(plan["total_tasks"],report["coverage"]["NEEDS_SOURCE_RESEARCH"])
        self.assertEqual({(r["entity_id"],r["topic_id"]) for r in plan["tasks"]},{(r["entity_id"],r["topic_id"]) for r in report["records"] if r["state"]=="NEEDS_SOURCE_RESEARCH"})
        self.assertEqual(plan["verified_cells_added"],0)
        self.assertTrue(all(r["publication_authorized"] is False for r in plan["tasks"]))

    def test_current_handoff_preserves_review_gates_and_no_duplicate_research(self):
        plan=build_current_handoff()
        self.assertEqual(plan["research_count"],419)
        self.assertEqual(plan["candidate_review_count"],471)
        self.assertEqual(plan["depth_review_count"],470)
        self.assertEqual(plan["accepted_count"],0)
        self.assertEqual(plan["statistical_reference_count"],272)
        self.assertEqual(sum(len(r["current_batch_references"]) for r in plan["candidate_review_tasks"]),105)
        tasks=plan["research_tasks"]+plan["candidate_review_tasks"]+plan["depth_review_tasks"]
        self.assertEqual(len({(r["entity_id"],r["topic_id"]) for r in tasks}),1360)
        self.assertTrue(all(r["publication_authorized"] is False for r in tasks))
        self.assertTrue(all(r["source_registry_ids"] and r["deep_facet_ids"] for r in plan["research_tasks"]))

    def test_bulk_register_references_prioritize_without_promoting(self):
        plan=build_current_handoff()
        rows=read(ROOT,"data/qa/phase2_bulk_register_cross_reference_v1.json")["records"]
        research_cells={(r["entity_id"],r["topic_id"]) for r in plan["research_tasks"]}
        cells={(r["entity_id"],r["topic_id"]) for r in rows} & research_cells
        self.assertEqual(plan["bulk_register_reference_count"],len(rows))
        self.assertEqual(plan["bulk_register_gap_cells"],len(cells))
        self.assertEqual(plan["research_count"],419)
        self.assertEqual(plan["accepted_count"],0)
        self.assertTrue(all(r["publication_authorized"] is False for r in rows))
        self.assertEqual({(r["entity_id"],r["topic_id"]) for r in plan["research_tasks"] if r["bulk_register_references"]},cells)
        self.assertTrue(all(r["bulk_register_references"] for r in plan["research_tasks"][:len(cells)]))
        self.assertTrue(all(r["state"]=="REFERENCE_ONLY_NEEDS_FACT_REVIEW" for r in rows))

    def test_station_reference_preserves_observation_scope(self):
        rows=read(ROOT,"data/qa/phase2_multi_source_candidate_batch_v11.json")["records"]
        self.assertEqual(len(rows),18)
        self.assertEqual(len({r["entity_id"] for r in rows}),8)
        self.assertEqual(len({(r["entity_id"],r["facet_id"],r["value"]["station"]) for r in rows}),18)
        self.assertTrue(all(not r["publication_authorized"] and r["source_access"]=="INDEXED_PDF_TEXT_READ_SCREENSHOT_UNAVAILABLE" for r in rows))
        self.assertTrue(all([v["year"] for v in r["value"]["annual_observations"]]==[2020,2022,2023,2024,2025] for r in rows))
        self.assertTrue(all("không đại diện toàn tỉnh" in r["scope"] for r in rows))

    def test_source_first_queue_partitions_remaining_tasks(self):
        plan=build_current_handoff()
        grouped=read(ROOT,"data/qa/phase2_source_first_queue_v1.json")
        rows=[r for b in grouped["batches"] for r in b["tasks"]]
        self.assertEqual(len(rows),plan["research_count"])
        self.assertEqual({(r["entity_id"],r["topic_id"]) for r in rows},
                         {(r["entity_id"],r["topic_id"]) for r in plan["research_tasks"]})
        self.assertTrue(all(not r["publication_authorized"] for r in rows))
        self.assertTrue(all(b["source_id"] in r["source_ids"] for b in grouped["batches"] for r in b["tasks"]))
        self.assertTrue(all(b["source_id"] in {"admin","gov"} for b in grouped["batches"] for r in b["tasks"] if r["topic_id"]=="topic:34"))

    def test_statistical_reference_keeps_original_evidence_and_missing_value(self):
        rows=read(ROOT,"data/qa/phase2_statistical_facet_reference_v1.json")["records"]
        self.assertEqual(len(rows),272)
        self.assertEqual(sum(r["value_available"] for r in rows),271)
        self.assertEqual(len({(r["entity_id"],r["facet_id"],r["claim_slot"],r["year"]) for r in rows}),272)
        cache={}
        for r in rows:
            path=r["source_file"]
            if path not in cache: cache[path]=read(ROOT,path)["records"]
            old=cache[path][r["source_record_index"]]
            self.assertEqual((old["entity_id"],old["matrix"],old["year"]),(r["entity_id"],r["matrix"],r["year"]))
            self.assertEqual(old["value"] is not None,r["value_available"])
            self.assertFalse(r["publication_authorized"])
        road=[r for r in rows if r["matrix"]=="PL.V12.03"]
        self.assertTrue(all(r["claim_slot"]=="road_transport_only" for r in road))

if __name__=="__main__":
    unittest.main()
