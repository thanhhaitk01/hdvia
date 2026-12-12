import unittest
import json
from datetime import date
from qa.selfqa_candidate_synthesis import FIXTURE, plans_by_subject, synthesize, compile_all, load_receipt


class CandidateSynthesisTests(unittest.TestCase):
    def fixture(self):
        return json.loads(FIXTURE.read_bytes())

    def test_exact_plan_and_no_publication(self):
        fixture=self.fixture()
        item=fixture["records"][0]
        row={"case_id":"c","subject":item["subject"],"domain":"FESTIVAL",
             "verified":False,"published":False,
             "event_reference_leads":[{"subject":item["subject"],"entity_id":item["entity_id"],
                                       "start":item["start"],"end":item["end"],"verified":False,
                                       "publication_authorized":False}]}
        result=synthesize(row,plans_by_subject(fixture,date(2026,12,12)))
        self.assertEqual(result["state"],"DRAFT_ANNOUNCED_PLAN_AWAIT_FULL_TEXT")
        self.assertFalse(result["counts_toward_acceptance"])
        self.assertFalse(result["live_confirmed"])
        self.assertIn("30/12/2026",result["draft"])
        row["domain"]="CURRENT"
        self.assertEqual(synthesize(row,plans_by_subject(fixture,date(2026,12,12)))["state"],"HOLD_REQUIRED_EVIDENCE")

    def test_scope_and_expiry(self):
        fixture=self.fixture()
        self.assertEqual(plans_by_subject(fixture,date(2026,12,14)),{})
        item=fixture["records"][0]
        row={"case_id":"c","subject":item["subject"],"domain":"FESTIVAL",
             "verified":False,"published":False,"event_reference_leads":[{"entity_id":"other"}]}
        self.assertEqual(synthesize(row,plans_by_subject(fixture,date(2026,12,12)))["state"],"HOLD_EVENT_SCOPE")

    def test_reject_tamper(self):
        with self.assertRaisesRegex(ValueError,"digest"):
            load_receipt(b"{}")


if __name__=="__main__":
    unittest.main()
