import unittest
from unittest.mock import patch
from qa.selfqa_batch_execution import retained,read_stable_batch,process_operational
from selfqa_feedback_loop import offline

class BatchExecutionTests(unittest.TestCase):
    def test_exact_retained_reference_dedup_and_no_scope_leak(self):
        url="https://example.org/notice"
        task={"entity_id":"dst:hoi-an","domain":"SERVICE",
              "operational_change_references":[
                  {"entity_id":"dst:hoi-an","publication_authorized":False,"source_urls":[url,url]},
                  {"entity_id":"dst:other","publication_authorized":False,"source_urls":["https://example.org/wrong"]}],
              "service_reference_leads":[{"requested_entity_id":"dst:hoi-an","operation_verified":False,"url":url}]}
        with offline():
            rows=retained(task)
        self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0]["kinds"]),2)
    def test_operational_batch_runs_real_evidence_and_answer_check(self):
        from research_brain import ResearchBrain
        from qa.selfqa_operational_handoff import plan
        from conversation_engine import ConversationIntelligenceEngine
        from knowledge_recognition import recognize
        from qa.knowledge_coverage_diagnostic import FLAGS
        import os
        case={"case_id":"qa:service","domain":"SERVICE","subject":"Đà Nẵng",
              "question":"Những dịch vụ thiết yếu quanh Đà Nẵng là gì và còn hoạt động không?"}
        with offline(),patch.dict(os.environ,FLAGS):
            rows=plan([case],recognize,ResearchBrain())
            result=process_operational(rows,ConversationIntelligenceEngine())
        self.assertEqual(result["cases_processed"],1)
        self.assertEqual(result["actual_answer_retests"],1)
        self.assertEqual(result["verified_claims"],0)
        self.assertEqual(result["published"],0)
        self.assertEqual(result["external_calls"],0)
        self.assertFalse(result["cases"][0]["quality_gap_closed"])
    def test_batched_provider_cap_and_reference_only(self):
        subjects=[{"entity_id":"qa:"+str(i),"name":"Địa điểm "+str(i)} for i in range(8)]
        calls=[]
        def read(params):
            calls.append(params)
            pages=[{"title":name,"pageprops":{},"revisions":[{"revid":123,
                    "slots":{"main":{"content":"== Kiến trúc ==\n"+("Nội dung mẫu kiểm thử. "*30)}}}]}
                   for name in params["titles"].split("|")]
            return {"ok":True,"data":{"query":{"pages":pages}}}
        with offline():
            result=read_stable_batch(subjects,reader=read)
        self.assertEqual(result["external_calls"],2)
        self.assertEqual(len(result["rows"]),8)
        self.assertFalse(result["publication_authorized"])
        self.assertTrue(all("section_signals" in row for row in result["rows"]))
        self.assertTrue(all("maxlag" in params for params in calls))
        calls.clear()
        def unavailable(params):
            calls.append(params)
            return {"ok":False}
        with offline():
            result=read_stable_batch(subjects,reader=unavailable)
        self.assertEqual(len(calls),1)
        self.assertEqual(result["state"],"PROVIDER_UNAVAILABLE_OR_THROTTLED")

    def test_cross_media_reference_reuses_scope_and_stops_on_mismatch(self):
        from qa.selfqa_batch_execution import cross_media_batch
        stable={"rows":[{"entity_id":"dst:hue","name":"Huế","provider_qid_lead":"Q36167"},
                        {"entity_id":"dst:other","name":"Khác","provider_qid_lead":"Q2"}]}
        seen=[]
        def read(params):
            seen.append(params)
            return {"ok":True,"data":{"query":{"pages":[
                {"title":"Huế","pageprops":{"wikibase_item":"Q36167"}}]}}}
        with offline(),patch("qa.selfqa_full_execution.read_media_links",
                             return_value=({"Huế":[{"filename":"QA.jpg","pixel_verified":False,
                                                       "published":False}]},2,None)) as lookup:
            result=cross_media_batch(stable,{"dst:hue":"Huế"},reader=read)
        self.assertEqual(seen[0]["titles"],"Huế")
        lookup.assert_called_once_with({"Huế":"Q36167"},reader=None)
        self.assertEqual(result["external_calls"],3)
        self.assertEqual(result["media_candidates"],1)
        self.assertFalse(result["identity_verified"])
        self.assertFalse(result["publication_authorized"])
        def wrong(params):
            return {"ok":True,"data":{"query":{"pages":[
                {"title":"Huế","pageprops":{"wikibase_item":"Q2"}}]}}}
        with offline(),patch("qa.selfqa_full_execution.read_media_links") as lookup:
            result=cross_media_batch(stable,{"dst:hue":"Huế"},reader=wrong)
        lookup.assert_not_called()
        self.assertEqual(result["state"],"HOLD_PROVIDER_ID_RECONCILIATION")
        self.assertEqual(result["external_calls"],1)
        with offline(),patch("qa.selfqa_full_execution.read_media_links") as lookup:
            result=cross_media_batch(stable,{"dst:hue":"Huế"},reader=lambda _:{"ok":False})
        lookup.assert_not_called()
        self.assertEqual(result["state"],"CROSS_REFERENCE_UNAVAILABLE")

if __name__=="__main__":
    unittest.main()
