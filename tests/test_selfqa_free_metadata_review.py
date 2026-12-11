import json
import unittest
from qa.selfqa_free_metadata_review import RECEIPT, groups, execute
from selfqa_feedback_loop import offline

class FreeMetadataReviewTests(unittest.TestCase):
    def snapshot(self):
        return json.loads(RECEIPT.read_bytes())

    def test_groups_reuse_page_ids_without_repeating_search(self):
        pending = groups(self.snapshot())
        self.assertEqual(len(pending["wikimedia_commons"]), 12)
        self.assertEqual(len(pending["wikipedia"]), 10)
        self.assertEqual(len(pending["wikipedia"][149090]["subjects"]), 3)

    def test_metadata_never_verifies_pixels_or_publishes(self):
        def collector(source, ids):
            pid = ids[0]
            item = groups(self.snapshot())[source][pid]
            page = {"pageid":pid, "title":item["search_title"], "ns":6 if source=="wikimedia_commons" else 0,
                    "lastrevid":1, "imageinfo":[{"descriptionurl":"https://commons.wikimedia.org/wiki/File:Fixture.jpg",
                    "extmetadata":{"Artist":{"value":"<b>Creator</b>"}, "LicenseShortName":{"value":"CC BY 4.0"}}}]}
            return {"ok":True,"data":{"query":{"pages":[page]}}}
        with offline():
            result = execute(self.snapshot(), collector=collector)
        self.assertEqual(result["attempted_calls"],2)
        self.assertEqual(result["verified"],0)
        self.assertEqual(result["published"],0)
        self.assertEqual(result["score_delta"],0)
        self.assertTrue(any(r["state"]=="HOLD_PIXEL_AND_ENTITY_REVIEW" and r["artist"]=="Creator" for r in result["rows"]))
        self.assertTrue(all(r["verified"] is False and r["published"] is False for r in result["rows"]))

    def test_provider_limit_stops_further_calls(self):
        calls=[]
        def collector(source, ids):
            calls.append(source)
            return {"ok":False,"status_code":429}
        with offline():
            result=execute(self.snapshot(),collector=collector)
        self.assertEqual(len(calls),1)
        self.assertEqual(result["stopped"],"PROVIDER_UNAVAILABLE_OR_LIMIT")

if __name__=="__main__":
    unittest.main()
