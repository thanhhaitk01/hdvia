import unittest
from hdvia_evolution_control import plan, extension_inventory, capability_review

SHA = "a" * 40


class EvolutionControlTests(unittest.TestCase):
    def test_extension_inventory(self):
        self.assertEqual([x["id"] for x in extension_inventory()], ["27", "28"])
        self.assertEqual(plan(SHA)["inventory_total"], 28)

    def test_success_does_not_authorize_release(self):
        report = plan(SHA, self_qa="success", integrity="success",
                      threshold="success", regression="success", learning="success")
        self.assertEqual(report["actions"], [])
        self.assertEqual(report["formal_acceptance"], "LOCKED")
        self.assertFalse(report["release_authorized"])
        self.assertFalse(report["production_write"])
        self.assertFalse(report["schema_change_authorized"])
        self.assertFalse(report["role_change_authorized"])
        self.assertEqual(report["external_ai_calls"], 0)
        self.assertTrue(report["project_180"]["state"].startswith("LOCKED"))

    def test_learning_failure_preserves_output(self):
        r = plan(SHA, learning="failure")
        action = next(x for x in r["actions"] if x["check"] == "learning")
        self.assertEqual(action["action"], "PRESERVE_AND_REVIEW_LEARNING_OUTPUT")
        self.assertFalse(action["automatic_production_write"])

    def test_failed_qa_proposes_not_applies_patch(self):
        r = plan(SHA, integrity="failure")
        self.assertEqual(next(x for x in r["actions"] if x["check"] == "integrity")["action"],
                         "DIAGNOSE_AND_PROPOSE_TESTED_PATCH")
        self.assertFalse(r["production_write"])

    def test_unknown_and_skipped_are_not_pass(self):
        r = plan(SHA, self_qa="skipped", regression="cancelled")
        self.assertEqual(len(r["actions"]), 5)
        self.assertTrue(all(x["action"] == "COLLECT_MISSING_EVIDENCE" for x in r["actions"]))

    def test_all_groups_and_processes_covered_without_inferred_success(self):
        r = plan(SHA, self_qa="success", integrity="success",
                 threshold="success", regression="success", learning="success")["capability_review"]
        self.assertEqual(len(r["groups"]), 12)
        self.assertEqual(len(r["processes"]), 28)
        self.assertEqual({i for g in r["groups"] for i in g["process_ids"]},
                         {f"{i:02d}" for i in range(1, 29)})
        self.assertTrue(all(p["reported_outcome"] == "unknown" for p in r["processes"]))

    def test_exact_process_failure_prioritized_without_granting_acceptance(self):
        r = capability_review(SHA, {
            "28": {"sha": SHA, "outcome": "failure", "evidence_id": "ci:recovery"},
            "03": {"sha": SHA, "outcome": "success", "evidence_id": "ci:verification"},
        })
        self.assertEqual(r["processes"][0]["id"], "28")
        self.assertEqual(r["processes"][-1]["id"], "03")
        self.assertEqual(r["processes"][-1]["acceptance"], "NOT_VERIFIED")
        self.assertFalse(r["release_authorized"])

    def test_reject_stale_and_invalid_evidence(self):
        for evidence in (
            {"29": None},
            {"01": {"sha": "b"*40, "outcome": "success", "evidence_id": "ci:1"}},
            {"01": {"sha": SHA, "outcome": True, "evidence_id": "ci:1"}},
            {"01": {"sha": SHA, "outcome": "success", "evidence_id": ""}},
        ):
            with self.assertRaises(ValueError):
                capability_review(SHA, evidence)

    def test_reject_bad_inputs(self):
        for sha in ("main", "", "x" * 40, None):
            with self.assertRaises(ValueError):
                plan(sha)
        for status in ("PASS", True, None, []):
            with self.assertRaises(ValueError):
                plan(SHA, integrity=status)


if __name__ == "__main__":
    unittest.main()
