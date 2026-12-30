import unittest
from qa.selfqa_authority_coverage import summarize


class AuthorityCoverageTests(unittest.TestCase):
    def test_separates_authority_availability_without_changing_scores(self):
        rows = [{"state": "LEDGER_UNAVAILABLE"}] * 272 + [{"state": "NOT_REQUESTED"}] * 28
        report = summarize(rows)
        self.assertEqual(report["states"], {"NOT_REQUESTED": 28, "LEDGER_UNAVAILABLE": 272,
                                            "LEDGER_VIEW_AVAILABLE": 0, "UNOBSERVED": 0})
        self.assertEqual(report["observed_answers"], 300)
        self.assertEqual(report["runtime_content_assessment"], "NOT_ASSESSED")
        self.assertFalse(report["publication_authorized"])
        self.assertEqual(report["added_calls"], 0)

    def test_unrecognized_and_available_states_do_not_certify_content(self):
        report = summarize([None, {}, {"state": []}, {"state": "unexpected"},
                            {"state": "LEDGER_VIEW_AVAILABLE", "publication_authorized": True}])
        self.assertEqual(report["states"]["UNOBSERVED"], 4)
        self.assertEqual(report["states"]["LEDGER_VIEW_AVAILABLE"], 1)
        self.assertFalse(report["publication_authorized"])
        self.assertEqual(report["runtime_content_assessment"], "NOT_ASSESSED")
