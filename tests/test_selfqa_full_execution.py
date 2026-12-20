import unittest
from qa.selfqa_full_execution import exact_media_ids, read_media_links, RetainedCollector
from selfqa_feedback_loop import offline


class FullExecutionTests(unittest.TestCase):
    def test_two_exact_qid_references_required(self):
        def ref(source,qid):
            return {"title":"Huế","source":source,"metadata_review":{
                "state":"HOLD_QUESTION_SCOPE_AND_CURRENT_EVIDENCE","wikidata_id":qid}}
        row={"subject":"Huế","domain":"MEDIA","references":[ref("wikipedia","Q1"),ref("wikivoyage","Q2")]}
        self.assertEqual(exact_media_ids([row]),{})
        row["references"][1]=ref("wikivoyage","Q1")
        self.assertEqual(exact_media_ids([row]),{"Huế":"Q1"})

    def test_provider_error_stops_without_second_call(self):
        calls=[]
        def reader(source,params):
            calls.append(source)
            return {"ok":False}
        with offline():
            links,count,stop=read_media_links({"Huế":"Q1"},reader=reader)
        self.assertEqual((links,count,stop),({},1,"WIKIDATA_UNAVAILABLE"))
        self.assertEqual(calls,["wikidata"])

    def test_metadata_not_comparable_claim(self):
        from evidence_engine import EvidenceEngine
        collector=RetainedCollector({"Huế":[{"wikidata_url":"https://www.wikidata.org/wiki/Q1",
             "filename":"Photo.jpg","qid":"Q1"}]},{"test":{"references":[]}})
        result=collector.collect({"question_id":"test","entity":"Huế","entity_id":"dst:hue",
                                  "domain":"MEDIA","question":"Ảnh nào?"})
        self.assertEqual(len(result["observations"]),1)
        self.assertNotEqual(EvidenceEngine().assess(result["observations"],"MEDIA")["status"],"VERIFIED")

if __name__=="__main__":
    unittest.main()
