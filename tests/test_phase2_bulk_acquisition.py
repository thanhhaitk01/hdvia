import unittest
from scripts.phase2_bulk_acquisition import build_plan,read,ROOT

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
        report=read(ROOT,"data/qa/phase2_coverage_v10.json")
        self.assertEqual(plan["total_tasks"],899)
        self.assertEqual(plan["total_tasks"],report["coverage"]["NEEDS_SOURCE_RESEARCH"])
        self.assertEqual({(r["entity_id"],r["topic_id"]) for r in plan["tasks"]},{(r["entity_id"],r["topic_id"]) for r in report["records"] if r["state"]=="NEEDS_SOURCE_RESEARCH"})
        self.assertEqual(plan["verified_cells_added"],0)
        self.assertTrue(all(r["publication_authorized"] is False for r in plan["tasks"]))

if __name__=="__main__":
    unittest.main()
