import unittest
from qa.integrated_internet_qa import choose,MAX_CASES,MAX_HTTP_CALLS,LiveTransport
from qa.rotating_knowledge_qa import pool

class IntegratedInternetQATests(unittest.TestCase):
    def test_retained_review_controls_are_not_new_research_completions(self):
        from qa.completed_research_answer_review import retained_controls
        from reviewed_heritage_claims import compile_reviewed_depth_claims
        from unittest.mock import patch
        rows=compile_reviewed_depth_claims()
        inventory={r["knowledge_id"]:r for r in rows}
        class Engine:
            def answer(self,q,**kw):
                assert kw["allow_inline_research"] is False
                return {"answer":"Chưa đủ thông tin","data_status":"UNKNOWN"}
        with patch("self_qa_loop.evaluate_case",return_value={"ok":False,"failures":["missing"]}):
            out=retained_controls(rows,Engine(),lookup=inventory.get,run_number=1)
        self.assertEqual(out["controls"],2)
        self.assertEqual(out["stale_revision_holds"],2)
        self.assertEqual(out["live_new_claims"],0)
        self.assertEqual(out["quality_gaps_closed"],0)
        self.assertFalse(out["publication_authorized"])

    def test_completed_research_review_retests_exact_revision_not_collection_status(self):
        from qa.completed_research_answer_review import retest,batch
        from unittest.mock import patch
        from reviewed_heritage_claims import compile_reviewed_depth_claims
        claim=next(r for r in compile_reviewed_depth_claims() if r["topic_id"]=="topic:18/customs")
        eid,topic,kid,rev=(claim[k] for k in ("entity_id","topic_id","knowledge_id","revision"))
        pending={"completion_id":"fixture:completion","record_id":"fixture:record","entity_id":eid,
                 "topic_id":topic,"domain":"CULTURE","question":"Phong tục "+claim["entity"],
                 "next_action":"RETEST_EXACT_PUBLISHED_ANSWER","review_only":True,
                 "source_read_authorized":False,"publication_authorized":False,
                 "consumer_check":{"status":"SELECTED_FOR_SYNTHESIS","consumer_confirmed":True,
                                   "entity_id":eid,"topic_id":topic,"knowledge_id":kid,"revision":rev}}
        class Engine:
            calls=0
            def answer(self,q,**kw):
                self.calls+=1
                assert kw["allow_inline_research"] is False
                return {"answer":claim["value"],"data_status":"VERIFIED",
                        "knowledge_evidence":[{"entity_id":eid,"claim_key":topic,"status":"VERIFIED",
                        "claim_revisions":[{"knowledge_id":kid,"revision":rev}],"source_urls":claim["sources"]}]}
        engine=Engine()
        self.assertFalse(retest({**pending,"next_action":"REVIEW_EXACT_CANDIDATE"},engine,lookup=lambda k:claim)["actual_answer_retested"])
        self.assertFalse(retest(pending,engine,lookup=lambda k:{**claim,"revision":rev+1})["actual_answer_retested"])
        self.assertEqual(engine.calls,0)
        with patch("cognitive_evidence_bridge.typed_review",return_value={"status":"TRACEABLE_SCOPE",
                 "matrix":[{"entity_id":eid,"topic_id":topic,"state":"TRACEABLE"}]}),patch("self_qa_loop.evaluate_case",return_value={"ok":True,"failures":[]}):
            result=batch([pending],engine,lookup=lambda k:claim)
        self.assertEqual(result["actual_answer_retests"],1)
        self.assertEqual(result["states"],{"TRACEABLE_ACTUAL_ANSWER_EDITORIAL_REVIEW_REQUIRED":1})
        self.assertEqual(result["quality_gaps_closed"],0)
        self.assertFalse(result["publication_authorized"])
        self.assertEqual(engine.calls,1)

    def test_quality_review_rotates_bounded_ready_inventory(self):
        from qa.completed_research_answer_review import batch,MAX_RETESTS
        from unittest.mock import patch
        pending=[{"completion_id":f"qa:{i:02d}","next_action":"RETEST_EXACT_PUBLISHED_ANSWER"}
                 for i in range(13)]
        seen=set()
        def review(row,engine,**kw):
            seen.add(row["completion_id"])
            return {"actual_answer_retested":False,"state":"HOLD"}
        with patch("qa.completed_research_answer_review.retest",side_effect=review):
            for n in range(1,14):
                result=batch(pending,None,lookup=lambda k:None,run_number=n)
                self.assertEqual(result["inspected"],MAX_RETESTS)
                self.assertEqual(result["quality_gaps_closed"],0)
        self.assertEqual(seen,{r["completion_id"] for r in pending})

    def test_retained_quality_queue_rechecks_current_completion_not_saved_receipt(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from qa.completed_research_answer_review import retained_pending
        from research_completion_ledger import ResearchCompletionLedger
        task={"entity_id":"qa:site","entity":"Điểm mẫu","question":"Lịch sử","domain":"HISTORY"}
        with TemporaryDirectory() as tmp:
            ledger=ResearchCompletionLedger(tmp)
            first=ledger.mark(task,{"decision":"DONE","quality_state":"WAITING_CURATOR"})
            review=ledger.pending_quality_review(task)
            path=Path(tmp)/"data/acquisition/continuous_learning_candidates.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"items":[],"quality_review":[{"identity":task,"review":review}]}))
            ledger.mark(task,{"decision":"DONE","quality_state":"WAITING_PUBLICATION"})
            current=retained_pending(tmp,ledger)
            self.assertEqual(current[first["completion_id"]]["next_action"],"REVIEW_PUBLICATION_HOLD")
            ledger.mark(task,{"decision":"RESEARCH_AGAIN"})
            self.assertEqual(retained_pending(tmp,ledger),{})

    def test_manual_provenance_receipt_does_not_certify_changed_claim(self):
        from qa.manual_provenance_recheck import audit
        from reviewed_heritage_claims import compile_reviewed_depth_claims
        rows=compile_reviewed_depth_claims()
        report=audit(rows)
        self.assertEqual(report["matched_claims"],11)
        self.assertEqual(report["other_claims_not_covered"],13)
        self.assertFalse(report["independent_live_fetch"])
        self.assertFalse(report["publication_authorized"])
        self.assertTrue(report["publisher_fields_sha256"])
        import json
        from qa.manual_provenance_recheck import PACKET
        packet=json.loads(PACKET.read_text(encoding="utf8"))
        packet["publisher_fields"][0]["decision_number"]="999999"
        self.assertEqual(audit(rows,packet)["matched_claims"],10)
        rows=[{**r,"value":"changed"} if r["knowledge_id"].endswith("20261215") else r for r in rows]
        self.assertEqual(audit(rows)["matched_claims"],0)

    def test_adaptive_qa_baseline_separates_contract_from_evidence_and_rejects_stale_answers(self):
        from qa.adaptive_selfqa import audit_baseline
        from qa.score_policy import RUBRIC_VERSION
        target="a"*40
        checks=[{"entity_name":"Hội An","query":f"Câu hỏi {i}","domain":"HISTORY",
                 "ok":True,"state":"TRACEABLE_ANSWER_PASSED"} for i in range(300)]
        checks[-1].update(ok=False,state="OPEN")
        answers=[{"question":r["query"],"answer":"Nội dung thử nghiệm","intent":"HISTORY","data_status":"VERIFIED"} for r in checks]
        report={"target_sha":target,"questions_evaluated":300,"passed":299,"failed":1,
                "quality_checks":checks,"failures":[{**checks[-1],"expected_domain":"HISTORY","failures":["topic_missing"]}]}
        actual={"target_sha":target,"answers":answers,"count":300}
        answers[0]["cognition_route_diagnostics"]={"state":"TYPED_READ_FAILED_LEGACY_FALLBACK"}
        for obsolete in (report, dict(report, review_version="retired")):
            with self.assertRaisesRegex(ValueError, "scoring version"):
                audit_baseline(obsolete, actual, target=target)
        report["review_version"] = RUBRIC_VERSION
        out=audit_baseline(report,actual,target=target)
        self.assertEqual(out["typed_read_failure_count"],1)
        self.assertTrue(out["typed_read_failure_cases"][0]["contract_pass"])
        self.assertFalse(out["typed_read_health_verified"])
        self.assertEqual(out["baseline_passed"],299)
        self.assertEqual(out["lanes"]["TRACEABLE_CONTRACT_PASS_REVIEW_REQUIRED"],299)
        self.assertEqual(out["lanes"]["ANSWER_OR_EDITORIAL_REVIEW"],1)
        self.assertFalse(out["owner_300_case_target_met"])
        self.assertFalse(out["formal_acceptance"])
        self.assertEqual(out["score_delta"],0)
        answers[0]["question"]="Wrong"
        with self.assertRaises(ValueError):
            audit_baseline(report,actual,target=target)

    def test_adaptive_qa_rotates_all_provinces_and_preserves_independent_expectations(self):
        from qa.adaptive_selfqa import select_challenges,run_challenges
        from province_data import PROVINCES_CURRENT
        national={"rows":[{"entity_id":"adm:"+str(p["code"]),"missing_requested_topics":["topic:25"]}
                          for p in PROVINCES_CURRENT]}
        seen=set()
        for number in range(1,7):
            selected=select_challenges(national,PROVINCES_CURRENT,number)
            self.assertEqual(len(selected),12)
            self.assertEqual(len({r["entity_id"] for r in selected}),6)
            self.assertTrue(all(r["expected_domain"]=="ECONOMY" and r["topic_id"]=="topic:25" for r in selected))
            seen.update(r["entity_id"] for r in selected)
        self.assertEqual(len(seen),34)
        # 17 runs x 6 visits = 102, exactly three visits per province.
        # Every facet must be exercised when all three are missing.
        from qa.adaptive_selfqa import FACETS
        all_missing={"rows":[{**r,"missing_requested_topics":list(FACETS)} for r in national["rows"]]}
        visited={(r["entity_id"],r["topic_id"]) for number in range(1,18)
                 for r in select_challenges(all_missing,PROVINCES_CURRENT,number)}
        self.assertEqual(len(visited),34*len(FACETS))
        class Engine:
            def answer(self,q,**kw):
                assert kw["allow_inline_research"] is False
                return {"answer":"Chưa có đủ dữ liệu","intent":"CULTURE","data_status":"UNKNOWN"}
        result=run_challenges(national,PROVINCES_CURRENT,1,Engine())
        self.assertEqual(result["cases"],12)
        self.assertEqual(result["states"],{"EXACT_SCOPE_OR_EVIDENCE_REVIEW":6})
        self.assertEqual(len(result["research_plans"]),6)
        self.assertTrue(all(not r["source_read_authorized"] and not r["execution_authorized"] for r in result["research_plans"]))
        self.assertEqual(result["score_delta"],0)

    def test_scholarly_title_screen_holds_off_topic_and_unconfirmed_scope(self):
        from qa.scholarly_metadata_probe import screen_relevance
        for title in ("Technical Assistance and Training in Integrated Provincial Planning : Quang Nam Province, Vietnam",
                      "Silica-scaled chrysophytes from Vietnam (Khanh Hoa and Quang Nam provinces)",
                      "The present strain rate of Quang Nam - Quang Ngai and the surrounding region"):
            row=screen_relevance({"title":title},"adm:48","topic:25")
            self.assertEqual(row["title_screen"]["state"],"HOLD_TITLE_TOPIC_UNCONFIRMED")
        row=screen_relevance({"title":"Nghề thủ công ở Hội An, Quảng Nam"},"adm:48","topic:25")
        self.assertEqual(row["title_screen"]["state"],"TITLE_SCOPE_AND_TOPIC_MATCH_REVIEW_REQUIRED")
        self.assertFalse(row["title_screen"]["scope_verified"])
        self.assertFalse(row["title_screen"]["claim_verified"])
        row=screen_relevance({"title":"Traditional craft villages in Vietnam"},"adm:48","topic:25")
        self.assertEqual(row["title_screen"]["state"],"HOLD_TITLE_SCOPE_UNCONFIRMED")
        row=screen_relevance({"title":"World Heritage Listing in Hoi An, Vietnam"},"dst:hoi-an","topic:18")
        self.assertEqual(row["title_screen"]["state"],"TITLE_SCOPE_AND_TOPIC_MATCH_REVIEW_REQUIRED")
        self.assertFalse(row["title_screen"]["claim_verified"])

    def test_national_bibliography_rotation_is_exact_and_bounded(self):
        from qa.scholarly_metadata_probe import national_queries,query_for_run,parameters,screen_relevance
        from province_data import PROVINCES_CURRENT
        rows=national_queries()
        self.assertEqual(len(rows),136)
        expected={"adm:"+str(p["code"]) for p in PROVINCES_CURRENT}
        self.assertEqual({r[0] for r in rows},expected)
        self.assertEqual(len({(r[0],r[1]) for r in rows}),136)
        self.assertEqual(len({r[2] for r in rows}),136)
        for n in range(4):
            self.assertEqual({r[0] for r in rows[n*34:(n+1)*34]},expected)
        self.assertEqual(query_for_run(4),rows[0])
        self.assertEqual(query_for_run(140),query_for_run(1))
        for eid,topic,query,_ in rows:
            self.assertEqual(parameters(query)["rows"],3)
            result=screen_relevance({"title":query},eid,topic)
            self.assertFalse(result["title_screen"]["claim_verified"])
            self.assertFalse(result["title_screen"]["scope_verified"])

    def test_scholarly_metadata_is_bounded_and_never_claim_evidence(self):
        from qa.scholarly_metadata_probe import run_probe,parameters,query_for_run
        calls=[]
        class Provider:
            def __init__(self,name,base_url,*args):
                self.name=name;self.base_url=base_url
            def get(self,path,params,**kw):
                return transport.get(self,path,params,**kw)
        def fake(provider,path,params,**kw):
            calls.append(params)
            assert path=="/works" and params["rows"]==3
            return {"ok":True,"status_code":200,"data":{"status":"ok","message-type":"work-list","message":{"items":[
                {"DOI":"10.1234/fixture","title":["Fixture research title"],"publisher":"Fixture publisher","type":"journal-article","issued":{"date-parts":[[2020]]},"abstract":"Do not retain"},
                {"DOI":"https://example.org/bad","title":["Wrong identifier"],"publisher":"Fixture publisher","type":"book","issued":{"date-parts":[[2020]]}}
            ]}}}
        transport=LiveTransport(fake)
        first=run_probe(1,provider_factory=Provider)
        self.assertEqual(first["metadata_count"],1)
        self.assertEqual(first["title_relevant_candidates"],0)
        self.assertEqual(first["state"],"HOLD_RELEVANCE_AND_REFINE_QUERY")
        self.assertNotIn("abstract",first["metadata"][0])
        self.assertFalse(first["independent_claim_support"])
        self.assertFalse(first["publication_authorized"])
        self.assertEqual(first["new_verified_facts"],0)
        second=run_probe(2,provider_factory=Provider)
        self.assertFalse(second["http_ok"])
        self.assertEqual(len(calls),1)
        with self.assertRaises(ValueError):
            parameters("arbitrary user text")

    def test_topical_review_rejects_stale_report_and_never_grants_execution(self):
        from qa.topical_review_bridge import plan_topical_review
        from unittest.mock import patch
        entity={"entity_id":"adm:48","name":"Đà Nẵng"}
        task={"task_id":"response-review:fixture","question":"Làng nghề Đà Nẵng",
              "intent":"ECONOMY","entity_ids":["adm:48"],"focus":"craft",
              "required_evidence":["specific craft"],"lane":"TOPICAL_EVIDENCE_AND_EDITORIAL_REVIEW"}
        report={"target_sha":"a"*40,"publication_authorized":False,"response_quality":{"review_tasks":[task]}}
        class Engine:
            def answer(self,q,**kw):
                self.calls=getattr(self,"calls",0)+1
                assert kw["allow_inline_research"] is False
                return {"answer":"Chưa đủ dữ kiện","data_status":"UNKNOWN"}
        e=Engine()
        with self.assertRaises(ValueError):
            plan_topical_review(report,target="b"*40,run_number=1,engine=e)
        with patch("knowledge_recognition.recognize",return_value={"entities":[entity]}),patch("knowledge_cognition.plan_query",return_value={"jobs":[{"entity":entity,"facet":"topic:25"}]}):
            out=plan_topical_review(report,target="a"*40,run_number=1,engine=e)
        self.assertEqual(e.calls,1)
        self.assertEqual(out["research_plans"],1)
        self.assertEqual(out["rows"][0]["remaining_scopes"],[{"entity_id":"adm:48","topic_id":"topic:25"}])
        p=out["rows"][0]["research_plans"][0]
        self.assertFalse(p["execution_authorized"])
        self.assertFalse(p["source_read_authorized"])
        self.assertFalse(p["publication_authorized"])
        self.assertEqual(out["quality_gaps_closed"],0)

    def test_integrated_report_binds_actual_sections_without_granting_authority(self):
        from qa.integrated_internet_qa import seal_integrated_report
        from knowledge_integrity import record_bytes, content_digest
        from release_integrity_signature import verify_manifest
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        report={"target_sha":"a"*40,"run_id":123,"cases":[{"status":"HOLD"}],
                "journey_trial":{"status":"ERROR"},"runtime_readiness":{"capability_acceptance":"NOT_VERIFIED"},
                "national_reviewed_claim_delivery":{"contract_pass":34},"formal_acceptance":False}
        receipt=seal_integrated_report(report)
        binding=receipt["binding"]
        self.assertEqual(binding["report_sha256"],content_digest(record_bytes(report)))
        self.assertEqual(receipt["section_checks"],4)
        self.assertFalse(receipt["release_authorized"])
        self.assertFalse(receipt["publication_authorized"])
        self.assertEqual(receipt["key_trust"],"DISPOSABLE_CI_SELF_TEST_NOT_TRUST_ANCHOR")
        public=Ed25519PublicKey.from_public_bytes(bytes.fromhex(receipt["public_key_hex"]))
        self.assertTrue(verify_manifest(receipt["manifest"],receipt["signature"],public,
            checkout=report["target_sha"],artifacts={"integrated-evidence-binding.json":record_bytes(binding)}))
        altered={**report,"cases":[{"status":"VERIFIED"}]}
        self.assertNotEqual(binding["report_sha256"],content_digest(record_bytes(altered)))
        self.assertNotEqual(binding["merkle_root"],seal_integrated_report(altered)["binding"]["merkle_root"])
        with self.assertRaises(ValueError):
            seal_integrated_report({**report,"integrity_receipt":receipt})

    def test_live_route_retest_uses_actual_answers_and_preserves_baseline(self):
        from qa.integrated_internet_qa import retest_live_route_gaps
        from api_adapters import OPEN_API_ADAPTER
        from unittest.mock import patch
        class Engine:
            def answer(self,query,**kw):
                assert OPEN_API_ADAPTER.live_routing is False
                return {"answer":"Chưa có đủ dữ liệu định tuyến đường bộ.", "intent":"ROUTE",
                        "data_status":"UNKNOWN","route_diagnostics":{"state":"PROVIDER_UNAVAILABLE"}}
        report={"failures":[{"expected_domain":"ROUTE","query":"Tuyến thay thế Đà Nẵng Hội An"}]}
        t=LiveTransport(lambda *_a,**_kw:None)
        with patch.object(OPEN_API_ADAPTER,"live_routing",False):
            result=retest_live_route_gaps(Engine(),t,report,1)
            self.assertFalse(OPEN_API_ADAPTER.live_routing)
        self.assertEqual(result["retested"],1)
        self.assertEqual(result["contract_pass"],0)
        self.assertEqual(result["formal_score_delta"],0)
        self.assertFalse(result["publication_authorized"])

    def test_quality_batch_reserves_retest_without_changing_case_budget(self):
        from qa.integrated_internet_qa import quality_batch
        rows=pool()
        first=choose(rows,{})
        entries={r["case_id"]:{"contract_pass":False,"live":True} for r in first}
        selected=quality_batch(rows,entries,2)
        self.assertEqual(len(selected),MAX_CASES)
        self.assertEqual(sum(r["role"]=="GUIDE" for r in selected),3)
        self.assertEqual(sum(r["case_id"] in entries for r in selected),2)
        self.assertEqual(len({r["case_id"] for r in selected}),MAX_CASES)
        other=quality_batch(rows,entries,3)
        self.assertNotEqual({r["case_id"] for r in selected if r["case_id"] in entries},
                            {r["case_id"] for r in other if r["case_id"] in entries})

    def test_independent_media_transport_is_bounded_and_no_asset_download(self):
        class Provider:
            name="openverse"
            base_url="https://api.openverse.org"
        calls=[]
        def response(*a,**kw):
            calls.append(kw)
            return {"ok":True,"status_code":200,"data":{"results":[]}}
        t=LiveTransport(response)
        params={"q":"Hội An","page_size":5,"excluded_source":"wikimedia",
                "license_type":"commercial","mature":"false"}
        self.assertFalse(t.get(Provider(),"/v1/images/abc/thumb/",params)["ok"])
        self.assertFalse(t.get(Provider(),"/v1/images/",{**params,"page":2})["ok"])
        self.assertTrue(t.get(Provider(),"/v1/images/",params)["ok"])
        self.assertFalse(t.get(Provider(),"/v1/images/",params)["ok"])
        self.assertEqual(len(calls),1)
        self.assertFalse(calls[0]["follow_redirects"])

    def test_depth_contract_uses_independent_expected_facet(self):
        from qa.heritage_answer_regression import depth_expected_domain
        from self_qa_loop import evaluate_case
        self.assertEqual(depth_expected_domain("topic:18/customs"),"CULTURE")
        self.assertEqual(depth_expected_domain("topic:20"),"RELIGION")
        self.assertEqual(depth_expected_domain("topic:25"),"ECONOMY")
        with self.assertRaises(KeyError):
            depth_expected_domain("topic:99")
        r=evaluate_case("làng nghề Huế","ECONOMY",{
            "intent":"ECONOMY","answer":"Làng nghề dệt thủ công tại Huế.",
            "data_status":"UNKNOWN"})
        self.assertFalse(r["ok"])
        self.assertIn("knowledge_gap_declared",r["failures"])
        r=evaluate_case("làng nghề Huế","ECONOMY",{
            "intent":"RELIGION","answer":"Làng nghề dệt thủ công tại Huế.",
            "data_status":"VERIFIED"})
        self.assertFalse(r["ok"])
        self.assertIn("intent:RELIGION",r["failures"])

    def test_new_craft_scope_delivers_exact_reviewed_records(self):
        from reviewed_heritage_claims import compile_reviewed_depth_claims
        import json
        from pathlib import Path
        reviewed=compile_reviewed_depth_claims()
        supplement=[r for r in reviewed if r["knowledge_id"].endswith("20261215")]
        self.assertEqual({r["entity_id"] for r in supplement},{"adm:01","adm:15","adm:24","adm:25","adm:46","adm:48","adm:51","adm:68","adm:82","adm:91","adm:92"})
        self.assertTrue(all(r["topic_id"]=="topic:25" for r in supplement))
        seed=json.loads(Path("data/warehouse/typed_knowledge_seed_v3.json").read_text(encoding="utf8"))
        indexed={r["knowledge_id"]:r for r in seed["records"]}
        self.assertTrue(all(indexed[r["knowledge_id"]]==r for r in supplement))

    def test_source_selection_distinguishes_independence_and_access_policy(self):
        from qa.integrated_internet_qa import reference_selection
        from universal_connector_manager import UniversalConnectorManager
        connected=UniversalConnectorManager(None).can_collect
        t=LiveTransport(lambda *a,**kw:None)
        task={"domain":"HISTORY","entity_id":"adm:46",
              "sources":["wikidata","wikipedia","wikivoyage","vn_state_archives","open_meteo"],
              "official_authority_review":{"accepted_metadata_count":2}}
        r=reference_selection(task,{"domain":"HISTORY","scope":"PROVINCE"},t,connected)
        self.assertEqual(r["selected_sources"],["wikipedia"])
        self.assertEqual(r["eligible_families"],["wikimedia"])
        self.assertEqual(r["live_source_diversity"],"SINGLE_ELIGIBLE_FAMILY")
        self.assertEqual(r["retained_official_metadata_count"],2)
        self.assertIn("NO_IMPLEMENTED_CONNECTOR",{h["reason"] for h in r["held_sources"]})
        self.assertIn("HOLD_COMMERCIAL_USE_TERMS",{h["reason"] for h in r["held_sources"]})
        self.assertFalse(r["publication_authorized"])
        t.blocked_families.add("WIKIMEDIA")
        r=reference_selection(task,{"domain":"HISTORY","scope":"PROVINCE"},t,connected)
        self.assertEqual(r["selected_sources"],[])
        self.assertEqual(r["live_source_diversity"],"NO_ELIGIBLE_FAMILY")

    def test_media_selection_uses_independent_family_and_respects_refusal(self):
        from qa.integrated_internet_qa import reference_selection
        from universal_connector_manager import UniversalConnectorManager
        connected=UniversalConnectorManager(None).can_collect
        t=LiveTransport(lambda *a,**kw:None)
        t.blocked_families.add("WIKIMEDIA")
        task={"domain":"MEDIA","sources":["wikidata","wikimedia_commons","openverse"]}
        r=reference_selection(task,{"domain":"MEDIA","scope":"PROVINCE"},t,connected)
        self.assertEqual(r["selected_sources"],["openverse"])
        self.assertTrue(r["media_lane"])
        self.assertEqual(r["selected_families"],["openverse"])
        t.calls.append({"provider":"openverse","ok":False})
        r=reference_selection(task,{"domain":"MEDIA","scope":"PROVINCE"},t,connected)
        self.assertEqual(r["selected_sources"],[])
        self.assertFalse(r["claim_verified"])

    def test_stage_budget_preserves_remaining_research_capacity(self):
        class Provider:
            name="wikipedia"
            base_url="https://vi.wikipedia.org"
        t=LiveTransport(lambda *a,**kw:{"ok":True,"status_code":200,"data":{"query":{"search":[]}}})
        with t.stage_budget(5):
            for _ in range(5):
                self.assertTrue(t.get(Provider(),"/w/api.php",{})["ok"])
            self.assertFalse(t.get(Provider(),"/w/api.php",{})["ok"])
        with t.stage_budget(3):
            for _ in range(3):
                self.assertTrue(t.get(Provider(),"/w/api.php",{})["ok"])
            self.assertFalse(t.get(Provider(),"/w/api.php",{})["ok"])
        self.assertEqual(len(t.calls),8)
        for _ in range(5):
            self.assertTrue(t.get(Provider(),"/w/api.php",{})["ok"])
        self.assertFalse(t.get(Provider(),"/w/api.php",{})["ok"])
        self.assertEqual(len(t.calls),MAX_HTTP_CALLS)

    def test_route_rotation_does_not_starve_cases_under_three_call_cap(self):
        from qa.integrated_internet_qa import retest_live_route_gaps
        from unittest.mock import patch
        gaps=[{"expected_domain":"ROUTE","query":f"case {i}","entity_name":"Hà Nội"} for i in range(8)]
        seen=set()
        class Engine:
            def answer(self,query,**kw):
                seen.add(query)
                return {"answer":"Chưa đủ dữ liệu", "intent":"ROUTE","data_status":"UNKNOWN"}
        # Even with only the first case served on each run, all eight get a turn.
        for n in range(1,9):
            t=LiveTransport(lambda *a,**kw:None)
            with patch("self_qa_loop.evaluate_case",return_value={"ok":False,"failures":["gap"]}):
                with t.stage_budget(1):
                    engine=Engine()
                    original=engine.answer
                    def answer(query,**kw):
                        t.calls.append({"provider":"osrm","http_status":200,"ok":True})
                        return original(query,**kw)
                    engine.answer=answer
                    r=retest_live_route_gaps(engine,t,{"failures":gaps},n)
                    self.assertEqual(r["retested"],1)
        self.assertEqual(len(seen),8)

    def test_bank_selection_is_balanced_and_no_repeat(self):
        rows=pool()
        self.assertEqual(len(rows),1200)
        selected=choose(rows,{})
        self.assertEqual(len(selected),MAX_CASES)
        self.assertEqual(len({r["domain"] for r in selected}),MAX_CASES)
        self.assertEqual(sum(r["role"]=="GUIDE" for r in selected),3)
        seen={r["case_id"]:{} for r in selected}
        self.assertFalse(set(seen)&{r["case_id"] for r in choose(rows,seen)})
    def test_all_bank_cases_can_be_selected_without_offline_answers(self):
        rows=pool();seen={}
        while True:
            selected=choose(rows,seen)
            if not selected:break
            seen.update({r["case_id"]:{} for r in selected})
        self.assertEqual(len(seen),1200)
    def test_retest_exact_unresolved_cases_and_nature_routing(self):
        from source_registry import source_keys_for
        rows=pool()
        selected=choose(rows,{})
        seen={r["case_id"]:{"contract_pass":i==0} for i,r in enumerate(selected)}
        retest=choose(rows,seen,retest_unresolved=True)
        self.assertEqual({r["case_id"] for r in retest},{k for k,v in seen.items() if not v["contract_pass"]})
        for domain in ("NATURE","RELIGION","DESTINATION","EVENT"):
            self.assertTrue(source_keys_for(domain))
        self.assertIn("wikipedia",source_keys_for("NATURE"))
    def test_reference_bridge_does_not_turn_unknown_into_verified(self):
        from research_reference_bridge import review_receipt,attach_reference
        from research_brain import ResearchBrain
        case=next(r for r in pool() if r["scope"]=="PROVINCE" and r["domain"]=="HISTORY")
        task,=ResearchBrain().plan([{"entity":case["subject"],"entity_id":"adm:"+case["province_code"],
            "question":case["question"],"domain":case["domain"],"publication_policy":"REVIEW_REQUIRED"}])
        task["integrated_review_case"]=case
        review={"status":"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","reference_only":True,
                "claim_verified":False,"reference":{"title":case["subject"],"revision":2,
                "page_id":3,"disambiguation":False,"excerpt_sha256":"a"*64}}
        receipt=review_receipt(task,review)
        self.assertIsNotNone(receipt)
        self.assertFalse(receipt["claim_verified"])
        answer={"data_status":"UNKNOWN","answer":"Chưa có đủ dữ liệu.",
                "places":[{"entity_id":task["entity_id"],"name":case["subject"]}]}
        updated=attach_reference(case["question"],answer,receipt)
        self.assertEqual(updated["data_status"],"UNKNOWN")
        self.assertEqual(updated["research_references"][0]["source_url"],"https://vi.wikipedia.org/w/index.php?oldid=2")
        self.assertNotIn("knowledge_evidence",updated)
        self.assertEqual(attach_reference("wrong",answer,receipt),answer)
        self.assertEqual(attach_reference(case["question"],{**answer,"places":[]},receipt),{**answer,"places":[]})
        review["reference"]["disambiguation"]=True
        self.assertIsNone(review_receipt(task,review))
    def test_retained_handoff_reopens_real_memory_and_rejects_mismatches(self):
        import tempfile
        from pathlib import Path
        from memory_brain import MemoryBrain
        from research_brain import ResearchBrain
        from qa.integrated_internet_qa import retained_handoff
        case=next(r for r in pool() if r["scope"]=="PROVINCE" and r["domain"]=="HISTORY")
        task,=ResearchBrain().plan([{"entity":case["subject"],"entity_id":"adm:"+case["province_code"],
            "question":case["question"],"domain":case["domain"],"publication_policy":"REVIEW_REQUIRED"}])
        task["integrated_review_case"]=case
        review={"status":"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","reference_only":True,
                "claim_verified":False,"reference":{"title":case["subject"],"revision":2,
                "page_id":3,"disambiguation":False,"excerpt_sha256":"a"*64}}
        child={**task,"task_id":"r:fixture-child","question":"Fixture followup","parent_task_id":task["task_id"]}
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            memory=MemoryBrain(root,runtime_root=root)
            receipt=memory.remember_reference_review(task,review)
            self.assertIsNotNone(receipt)
            memory.remember_task(child)
            self.assertEqual(retained_handoff(root,task,receipt,[child]),(receipt,1))
            self.assertEqual(retained_handoff(root,task,None,[child]),(None,1))
            with self.assertRaises(ValueError):
                retained_handoff(root,task,{**receipt,"revision":3},[child])
            with self.assertRaises(ValueError):
                retained_handoff(root,task,receipt,[{**child,"question":"Changed"}])
            with self.assertRaises(ValueError):
                retained_handoff(root,task,receipt,[{**child,"task_id":"missing"}])
    def test_journey_weather_failure_is_not_live(self):
        from unittest.mock import patch
        from journey_engine.engine import JourneyIntelligenceEngine
        from api_adapters import OPEN_API_ADAPTER
        engine=JourneyIntelligenceEngine()
        with patch.object(OPEN_API_ADAPTER,"weather",return_value={"ok":False,"freshness":{"state":"ERROR"}}):
            rows=engine._open_meteo({"name":"Đà Nẵng","lat":16.05,"lon":108.2})
        self.assertTrue(rows)
        self.assertTrue(all(row["provider_state"]=="ERROR" and row["code"]==-1 for row in rows))
    def test_transport_cap_and_refusal(self):
        # Unit-test the safety gate only, not a live question or provider success.
        class P:
            base_url="https://vi.wikipedia.org"
            name="wikipedia"
        def refusal(*a,**kw):
            self.assertEqual(kw["max_attempts"],1)
            self.assertFalse(kw["follow_redirects"])
            return {"ok":False,"status_code":429,"failure_class":"RATE_LIMIT"}
        t=LiveTransport(refusal)
        self.assertFalse(t.get(P())["ok"])
        self.assertTrue(t.stopped)
        self.assertEqual(t.get(P())["failure_class"],"QA_SCOPE_HOLD")
        self.assertEqual(len(t.calls),1)
        t=LiveTransport(refusal);t.calls=[{}]*MAX_HTTP_CALLS
        self.assertEqual(t.get(P())["failure_class"],"QA_SCOPE_HOLD")
    def test_release_alignment_distinguishes_older_missing_and_revoked_without_writes(self):
        from knowledge_release_alignment import compare_inventory
        from reviewed_heritage_claims import compile_reviewed_depth_claims
        from copy import deepcopy
        rows=compile_reviewed_depth_claims()[:5]
        actual=[deepcopy(rows[0]),{**rows[1],"revision":2},
                {**rows[2],"status":"REVOKED"},{**rows[3],"value":"conflicting value"}]
        original=deepcopy(actual)
        r=compare_inventory(rows,actual)
        self.assertEqual(r["states"],{"EXACT":1,"NEWER_REVISION_REVIEW":1,
            "REVOKED_PRESERVE":1,"SAME_REVISION_CONFLICT_HOLD":1,"MISSING_REVIEWED_REVISION":1})
        self.assertFalse(r["all_expected_exact"])
        self.assertEqual(actual,original)
        self.assertEqual(r["production_writes"],0)
        self.assertFalse(r["publication_authorized"])
        self.assertTrue(compare_inventory(rows,rows)["all_expected_exact"])
        with self.assertRaises(ValueError):
            compare_inventory(rows,actual+actual[:1])

    def test_reviewed_increment_replay_repairs_handoff_and_rejects_conflict(self):
        from qa.integrated_internet_qa import append_reviewed_increment
        from reviewed_heritage_claims import compile_reviewed_depth_claims
        from copy import deepcopy
        row=compile_reviewed_depth_claims()[0]
        class Ledger:
            rows={}
            def current(self,key): return self.rows.get(key)
            def append(self,r,expected_revision):
                assert expected_revision==0 and r["knowledge_id"] not in self.rows
                self.rows[r["knowledge_id"]]=deepcopy(r)
                return "COMMITTED"
        class Bus:
            events={}
            def publish(self,kind,payload):
                self.events[(kind,payload["knowledge_id"])]=deepcopy(payload)
        class Sync:
            def __init__(self,bus): self.bus=bus;self.seen=set()
            def sync(self):
                pending=set(self.bus.events)-self.seen
                self.seen.update(pending)
                return {"ok":True,"processed":len(pending)}
        ledger=Ledger();bus=Bus();sync=Sync(bus)
        # Simulate a crash after ledger append but before event dispatch.
        ledger.rows[row["knowledge_id"]]=deepcopy(row)
        self.assertEqual(append_reviewed_increment(ledger,bus,sync,[row]),
                         {"written":0,"dispatches_processed":2})
        self.assertEqual(append_reviewed_increment(ledger,bus,sync,[row]),
                         {"written":0,"dispatches_processed":0})
        with self.assertRaises(ValueError):
            append_reviewed_increment(ledger,bus,sync,[{**row,"status":"CANDIDATE"}])
        ledger.rows[row["knowledge_id"]]["status"]="REVOKED"
        with self.assertRaises(ValueError):
            append_reviewed_increment(ledger,bus,sync,[row])
        self.assertEqual(ledger.current(row["knowledge_id"])["status"],"REVOKED")

    def test_provider_refusal_isolated_without_family_evasion(self):
        class Wiki:
            base_url="https://vi.wikipedia.org"
            name="wikipedia"
        class Commons:
            base_url="https://commons.wikimedia.org"
            name="wikimedia_commons"
        class Weather:
            base_url="https://api.open-meteo.com"
            name="open_meteo"
        calls=[]
        def response(provider,*args,**kwargs):
            calls.append(provider.name)
            if provider.name=="wikipedia":
                return {"ok":False,"status_code":429,"failure_class":"RATE_LIMIT"}
            return {"ok":True,"status_code":200,"data":{"fixture":True}}
        transport=LiveTransport(response)
        self.assertFalse(transport.get(Wiki())["ok"])
        self.assertEqual(transport.get(Commons())["failure_class"],"QA_SCOPE_HOLD")
        self.assertTrue(transport.get(Weather())["ok"])
        self.assertEqual(calls,["wikipedia","open_meteo"])
        self.assertEqual(transport.blocked_families,{"WIKIMEDIA"})
        self.assertEqual(transport.deferred_calls,1)
        transport.local_only=True
        self.assertFalse(transport.get(Weather())["ok"])
        self.assertEqual(len(calls),2)

    def test_selection_reaches_all_provinces_and_counts_live_separately(self):
        from qa.integrated_internet_qa import national_coverage
        rows=pool()
        seen={}
        for _ in range(8):
            batch=choose(rows,seen)
            self.assertEqual(len(batch),6)
            local=[r["province_code"] for r in batch if r["scope"]=="PROVINCE"]
            self.assertEqual(len(local),len(set(local)))
            seen.update({r["case_id"]:{"live":False,"contract_pass":None} for r in batch})
        coverage=national_coverage(rows,seen)
        self.assertEqual(coverage["provinces_total"],34)
        self.assertEqual(coverage["provinces_visited"],34)
        self.assertEqual(coverage["provinces_live"],0)

    def test_reference_or_wrong_subject_cannot_count_as_exact_claim_support(self):
        from qa.integrated_internet_qa import answer_evidence_diagnostics
        case={"scope":"PROVINCE","province_code":"48"}
        evidence={"entity_id":"adm:48","status":"VERIFIED","claim_ids":["k:1"],
                  "source_urls":["https://example.org/evidence"]}
        answer={"data_status":"VERIFIED","subjects":[{"entity_id":"adm:48"}],
                "knowledge_evidence":[evidence]}
        self.assertTrue(answer_evidence_diagnostics(case,answer)["exact_claim_support_signal"])
        for altered in ({**answer,"data_status":"REFERENCE"},
                        {**answer,"answer_scope_gaps":["missing"]},
                        {**answer,"subjects":[{"entity_id":"dst:da-nang"}]},
                        {**answer,"knowledge_evidence":[{**evidence,"entity_id":"adm:01"}]},
                        {**answer,"knowledge_evidence":[{**evidence,"source_urls":[]}]},
                        {**answer,"cognition":{"complete":False}}):
            self.assertFalse(answer_evidence_diagnostics(case,altered)["exact_claim_support_signal"])
        self.assertFalse(answer_evidence_diagnostics(case,answer)["publication_authorized"])

if __name__=="__main__":
    unittest.main()


def test_source_hold_inventory_counts_unique_sources_not_occurrences():
    from qa.integrated_internet_qa import source_hold_inventory
    cases=[{"domain":"HISTORY","source_selection":{"held_sources":[
        {"source":"a","reason":"NO_IMPLEMENTED_CONNECTOR"},
        {"source":"b","reason":"HOLD_SOURCE_ACCESS_TERMS"}]}},
        {"domain":"CULTURE","source_selection":{"held_sources":[
        {"source":"a","reason":"NO_IMPLEMENTED_CONNECTOR"}]}}]
    report=source_hold_inventory(cases)
    assert report["unique_sources"]==2
    assert report["unique_sources_by_reason"]["NO_IMPLEMENTED_CONNECTOR"]==1
    row=next(r for r in report["rows"] if r["source"]=="a")
    assert row["occurrences"]==2 and row["domains"]==["CULTURE","HISTORY"]
    assert not report["publication_authorized"]


def test_source_hold_inventory_separates_access_and_connector_work():
    from qa.integrated_internet_qa import source_hold_inventory
    report=source_hold_inventory([{"domain":"CULTURE","source_selection":{"held_sources":[
        {"source":"alias","reason":"NO_IMPLEMENTED_CONNECTOR","connector_available":False,
         "access_state":"FREE_REFERENCE_CANDIDATE"},
        {"source":"archive","reason":"NO_IMPLEMENTED_CONNECTOR","connector_available":False,
         "access_state":"HOLD_SOURCE_ACCESS_TERMS"}]}}])
    assert report["connector_candidates_without_access_hold"]==["alias"]
    assert report["missing_connector_and_access_review"]==["archive"]
    assert report["unique_sources"]==2


class DisposableServicePortTests(unittest.TestCase):
    def test_dynamic_local_port_and_exact_fixture_identity(self):
        from qa.integrated_internet_qa import disposable_qa_dsn
        env={"HDVIA_INTEGRATED_QA_SERVICE_PORT":"39123",
             "HDVIA_QA_KNOWLEDGE_DATABASE_URL":"host=127.0.0.1 port=39123 dbname=hdvia_integrated_qa user=hdvia_test password=hdvia_ci_fixture_only"}
        self.assertEqual(disposable_qa_dsn(env),env["HDVIA_QA_KNOWLEDGE_DATABASE_URL"])
        for port in ("","0","65536","039123","39123 host=other","１２３４"):
            with self.subTest(port=port),self.assertRaises(RuntimeError):
                disposable_qa_dsn({**env,"HDVIA_INTEGRATED_QA_SERVICE_PORT":port})
        for dsn in (env["HDVIA_QA_KNOWLEDGE_DATABASE_URL"].replace("127.0.0.1","example.invalid"),
                    env["HDVIA_QA_KNOWLEDGE_DATABASE_URL"].replace("hdvia_test","owner"),
                    env["HDVIA_QA_KNOWLEDGE_DATABASE_URL"].replace("39123","39124")):
            with self.assertRaises(RuntimeError):
                disposable_qa_dsn({**env,"HDVIA_QA_KNOWLEDGE_DATABASE_URL":dsn})
