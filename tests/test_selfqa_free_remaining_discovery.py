import json
import unittest
from qa.selfqa_free_remaining_discovery import pending_groups, run
from qa.selfqa_free_metadata_review import RECEIPT
from selfqa_feedback_loop import offline


class FreeRemainingDiscoveryTests(unittest.TestCase):
    def fixture(self):
        old=json.loads(RECEIPT.read_text(encoding="utf-8"))
        rows=[{"subject":r["subject"],"domain":r["domain"],"entity_id":"dst:test",
               "case_id":str(i),"free_reference_candidates":[r["source"]]}
              for i,r in enumerate(old["receipt"]["results"])]
        rows.extend({"subject":"Đà Nẵng","domain":domain,"entity_id":"dst:da-nang",
                     "case_id":domain,"free_reference_candidates":["wikivoyage"]}
                    for domain in ("SERVICE","SAFETY"))
        return {"rows":rows},old

    def test_reuses_prior_and_deduplicates_shared_query(self):
        review,old=self.fixture()
        with offline():
            tasks=pending_groups(review,old)
        self.assertEqual(len(tasks),1)
        self.assertEqual({g["domain"] for g in tasks[0]["linked_groups"]},{"SERVICE","SAFETY"})

    def test_provider_failure_stops_without_publication(self):
        review,old=self.fixture()
        def fake(tasks):
            task=tasks[0]
            return {"attempted_calls":1,"results":[{**task,"http_status":429,"leads":[],
                    "verified":False,"published":False}],"stopped":"PROVIDER_LIMIT_OR_UNAVAILABLE",
                    "verified":0,"published":0,"score_delta":0}
        with offline():
            result=run(review,old,executor=fake)
        self.assertEqual(result["attempted_calls"],1)
        self.assertEqual(result["stopped"],"PROVIDER_LIMIT_OR_UNAVAILABLE")
        self.assertEqual(result["verified"],0)
        self.assertEqual(result["published"],0)

if __name__ == "__main__":
    unittest.main()
