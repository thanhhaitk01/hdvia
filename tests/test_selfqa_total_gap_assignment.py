import json
import unittest
from unittest.mock import patch
from qa.selfqa_total_gap_assignment import assemble, read_metadata, finish_all, RECEIPT, OLD_METADATA, NEW_DISCOVERY
from selfqa_research_queue import digest
from selfqa_feedback_loop import offline


class TotalGapAssignmentTests(unittest.TestCase):
    def test_retained_sources_are_deduplicated_without_network(self):
        with offline():
            refs,links,done=assemble(*(json.loads(p.read_bytes()) for p in (RECEIPT,OLD_METADATA,NEW_DISCOVERY)))
        self.assertEqual(len(done),32)
        self.assertLessEqual(len(refs),96)
        self.assertEqual(sum("metadata_review" in v for v in refs.values()),22)
        self.assertTrue(links)

    def test_read_stops_on_provider_limit(self):
        refs={("wikipedia",1):{"source":"wikipedia","page_id":1,"title":"Huế"}}
        with offline():
            count,state=read_metadata(refs,reader=lambda source,ids:{"ok":False,"status_code":429})
        self.assertEqual(count,1)
        self.assertEqual(state,"PROVIDER_UNAVAILABLE_OR_LIMIT")

    def test_retest_cannot_publish_or_raise_acceptance(self):
        q="Lễ hội sắp tới ở Huế?"
        cid=digest(json.dumps(["Huế","FESTIVAL",q],ensure_ascii=False).encode())
        report={"failed":1,"failures":[{"entity_name":"Huế","expected_domain":"FESTIVAL","query":q,"failures":["gap"]}]}
        handoff={"cases":[{"case_id":cid,"subject":"Huế","domain":"FESTIVAL","layer":"DYNAMIC_OR_OPERATIONAL"}]}
        review={"rows":[{"case_id":cid}]}
        with patch("qa.selfqa_cross_engine_source_review.exact_scope",return_value="dst:hue"):
            rows=finish_all(report,handoff,review,{}, {},answer=lambda q:{"answer":"Fixture","data_status":"LIVE"},
                            evaluate=lambda *args:{"ok":True,"failures":[]})
        self.assertTrue(rows[0]["retest_pass"])
        self.assertFalse(rows[0]["verified"])
        self.assertFalse(rows[0]["published"])
        self.assertEqual(rows[0]["state"],"HOLD_LIVE_OR_QUESTION_EVIDENCE")


if __name__=="__main__":
    unittest.main()
