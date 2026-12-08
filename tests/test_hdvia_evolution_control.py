import unittest
from hdvia_evolution_control import plan, extension_inventory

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

    def test_reject_bad_inputs(self):
        for sha in ("main", "", "x" * 40, None):
            with self.assertRaises(ValueError):
                plan(sha)
        for status in ("PASS", True, None, []):
            with self.assertRaises(ValueError):
                plan(SHA, integrity=status)


if __name__ == "__main__":
    unittest.main()
