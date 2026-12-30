import pytest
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
    def test_weather_retained_references_are_exact_scope_and_not_live(self):
        from source_registry import official_weather_reference
        exact=retained({"entity_id":"dst:tam-ky","domain":"WEATHER"})
        other=retained({"entity_id":"dst:hoi-an","domain":"WEATHER"})
        ref=official_weather_reference("dst:tam-ky")
        station=ref["station_reference"]["url"]
        self.assertIn(station,{r["url"] for r in exact})
        self.assertNotIn(station,{r["url"] for r in other})
        rss=next(r for r in exact if r["url"]==ref["rss_directory"])
        self.assertEqual(rss["access_classification"],"NONCOMMERCIAL_SERVICE_ONLY")
        self.assertFalse(ref["forecast_values_verified"])
        self.assertFalse(ref["automatic_collection"])
        self.assertFalse(ref["publication_authorized"])
        self.assertFalse(ref["commercial_permission_confirmed"])

    @pytest.mark.usefixtures("model_research_stop")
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
    def test_same_run_route_handoff_keeps_scope_and_does_not_close_gap(self):
        import os,copy
        from qa.selfqa_batch_execution import attach_integrated_route_results
        from qa.integrated_internet_qa import POLICY
        from knowledge_integrity import record_bytes,content_digest
        target="a"*40
        row={"case_id":"case1","domain":"ROUTE","subject":"Huế","question":"Huế đến Đà Nẵng"}
        live={"case_id":"case1","subject":"Huế","question":row["question"],
              "provider_live":True,"contract_pass":True,"state":"ESTIMATE",
              "route_option_count":2,"failures":[],"publication_authorized":False,
              "http_receipts":[{"provider":"osrm","ok":True,"http_status":200}]}
        integrated={"policy":POLICY,"target_sha":target,"selfqa_report_sha256":"b"*64,
                    "run_id":int(os.getenv("GITHUB_RUN_ID","1")),
                    "publication_authorized":False,"formal_acceptance":False,
                    "route_gap_retest":{"results":[live]}}
        def reseal(doc):
            doc.pop("integrity_receipt",None)
            doc["integrity_receipt"]={"publication_authorized":False,"binding":{
                "target_sha":target,"report_sha256":content_digest(record_bytes(doc))}}
        reseal(integrated)
        operational={"cases":[{"case_id":"case1","quality_gap_closed":False}]}
        r=attach_integrated_route_results(operational,[row],integrated,target=target,report_sha="b"*64)
        self.assertEqual(r["live_contract_pass"],1)
        self.assertFalse(operational["cases"][0]["quality_gap_closed"])
        self.assertFalse(operational["cases"][0]["integrated_route_retest"]["weather_safety_verified"])
        altered=copy.deepcopy(integrated)
        altered["route_gap_retest"]["results"][0]["question"]="Khác"
        with self.assertRaises(ValueError):
            attach_integrated_route_results(operational,[row],altered,target=target,report_sha="b"*64)
        reseal(altered)
        with self.assertRaises(ValueError):
            attach_integrated_route_results(operational,[row],altered,target=target,report_sha="b"*64)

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

    def test_checkpoint_replay_preserves_held_ids_and_cooldown(self):
        from qa.selfqa_batch_checkpoint import restore,retry_due
        from datetime import datetime,timezone,timedelta
        clock=datetime(2026,12,14,tzinfo=timezone.utc)
        stable={"rows":[{"entity_id":"dst:hue","name":"Huế","provider_qid_lead":"Q36167",
                         "state":"HOLD_CLAIM_REVIEW","revision":123,
                         "source_url":"https://vi.wikipedia.org/w/index.php?oldid=123","section_signals":[]}],
                "claim_verified":False,"publication_authorized":False,"external_calls":2}
        media={"rows":[{"entity_id":"dst:hue","subject":"Huế","provider_qid_lead":"Q36167",
                        "provider_id_agrees":True,"identity_verified":False,"publication_authorized":False,
                        "candidates":[]}],"identity_verified":False,"pixel_verified":False,
               "publication_authorized":False,"state":"WIKIDATA_UNAVAILABLE","external_calls":2}
        doc={"target_sha":"a"*40,"report_sha256":"b"*64,"policy":"ISOLATED_BATCH_EXECUTION_REFERENCE_ONLY",
             "production_writes":0,"paid_ai_calls":0,"score_delta":0,"formal_acceptance":"LOCKED",
             "stable_reference":stable,"media_reference":media}
        args={"expected_sha":"a"*40,"expected_run":12,"stable_subjects":[{"entity_id":"dst:hue","name":"Huế"}],
              "media_subjects":{"dst:hue":"Huế"},"now":clock}
        with offline():
            s,m,lineage=restore(doc,**args)
            self.assertEqual(s["external_calls"],0)
            self.assertEqual(m["external_calls"],0)
            self.assertEqual(m["matched_provider_ids"],1)
            self.assertFalse(retry_due(m,lineage,now=clock+timedelta(hours=23)))
            self.assertTrue(retry_due(m,lineage,now=clock+timedelta(hours=24)))
            doc["reference_checkpoint"]=lineage
            s2,m2,old=restore(doc,**{**args,"now":clock+timedelta(hours=1)})
            self.assertEqual(old,lineage)
            self.assertEqual(m2["matched_provider_ids"],1)
            _,m3,_=restore(doc,**{**args,"media_subjects":{"dst:other":"Khác"}})
            self.assertEqual(m3["matched_provider_ids"],0)
            with self.assertRaises(ValueError):
                restore({**doc,"target_sha":"c"*40},**args)
            with self.assertRaises(ValueError):
                restore({**doc,"media_reference":{**media,"publication_authorized":True}},**args)
            with self.assertRaises(ValueError):
                restore({**doc,"reference_replay":{"state":"HOLD_PREVIOUS_REFERENCE_RECEIPT"}},**args)
            with self.assertRaises(ValueError):
                restore({**doc,"reference_checkpoint":None,
                         "stable_reference":{**stable,"external_calls":0}},**args)


if __name__=="__main__":
    unittest.main()
