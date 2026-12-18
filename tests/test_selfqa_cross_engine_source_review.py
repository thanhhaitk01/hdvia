import unittest
from unittest.mock import patch
from selfqa_feedback_loop import offline
from qa.selfqa_cross_engine_source_review import exact_scope, review

class CrossEngineSourceReviewTests(unittest.TestCase):
    def test_ambiguous_or_mismatched_scope_is_held(self):
        with offline():
            self.assertEqual(exact_scope("Lịch sử Hội An", "Hội An"), "dst:hoi-an")
            self.assertIsNone(exact_scope("Lịch sử Hội An", "Huế"))
            self.assertIsNone(exact_scope("So sánh Hội An và Huế", "Hội An"))
            with patch("knowledge_recognition.recognize", return_value={
                    "entities": [{"name": "Hội An", "entity_id": "dst:hoi-an",
                                  "is_geographic": True, "recognition_status": "PENDING_OFFICIAL_RECONCILIATION"}]}):
                self.assertIsNone(exact_scope("Lịch sử Hội An", "Hội An"))

    def test_retained_reference_review_preserves_exact_missing_facets(self):
        from selfqa_research_queue import retained_review
        task = {"entity": "Hội An", "entity_id": "dst:hoi-an", "domain": "CULTURE",
                "question": "Tìm hiểu nghề truyền thống và phong tục Hội An",
                "required_claim_scopes": [
                    {"entity_id": "dst:hoi-an", "topic_id": "topic:25"},
                    {"entity_id": "dst:hoi-an", "topic_id": "topic:18/customs"}]}
        claims = [{"entity_id": "dst:hoi-an", "topic_id": topic, "knowledge_id": topic}
                  for topic in ("topic:18", "topic:25", "topic:18/customs")]
        claims.append({"entity_id": "dst:hue", "topic_id": "topic:25",
                       "knowledge_id": "wrong-place"})
        with offline(), patch("knowledge_recognition.recognize", return_value={
                "entities": [{"entity_id": "dst:hoi-an", "name": "Hội An",
                              "is_geographic": True}]}), \
                patch("knowledge_layer.exact_place_claims") as legacy, \
                patch("knowledge_layer.load_typed_claims", return_value=claims), \
                patch("knowledge_claims.claim_source_urls", return_value=["https://example.invalid/ref"]):
            state, pointers = retained_review(task)
            self.assertEqual(state, "REVIEW_RETAINED_SCOPE")
            self.assertEqual({p["topic_id"] for p in pointers},
                             {"topic:25", "topic:18/customs"})
            legacy.assert_not_called()
            self.assertEqual(retained_review({**task, "entity_id": "dst:hue"}),
                             ("HOLD_IDENTITY_REVIEW", []))
            self.assertEqual(retained_review({**task, "topic_id": "topic:18"}),
                             ("HOLD_IDENTITY_REVIEW", []))
            self.assertEqual(retained_review({**task, "required_claim_scopes": [
                {"entity_id": "dst:hoi-an", "topic_id": "topic:20"}]}),
                ("MISSING_SCOPED_SOURCE", []))

    def test_legacy_publisher_leads_are_not_typed_claim_matches(self):
        from selfqa_research_queue import retained_review
        eid = "dst:hoi-an"
        task = {"entity": "Hội An", "entity_id": eid, "domain": "CULTURE",
                "question": "Tín ngưỡng và phong tục Hội An",
                "required_claim_scopes": [{"entity_id": eid, "topic_id": "topic:20"},
                                          {"entity_id": eid, "topic_id": "topic:18/customs"}]}
        record = {"id": "legacy-religion", "destination": "Hội An",
                  "domain": "RELIGION", "status": "VERIFIED",
                  "source_type": "curated_official_reference",
                  "verification_scope": "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY"}
        with offline(), patch("knowledge_recognition.recognize", return_value={
                "entities": [{"name": "Hội An", "entity_id": eid, "is_geographic": True}]}), \
                patch("knowledge_layer.load_typed_claims", return_value=[]), \
                patch("knowledge_layer.exact_place_claims", return_value=[
                    record, {**record, "id": "wrong", "entity_id": "dst:hue"},
                    {**record, "id": "culture", "domain": "CULTURE"},
                    {**record, "id": "withdrawn", "valid_to": "2026-12-01"}]), \
                patch("conversation_engine._published_source_urls",
                      return_value=["https://example.invalid/ref"]):
            state, pointers = retained_review(task)
            self.assertEqual(state, "REVIEW_LEGACY_SOURCE_LEADS")
            self.assertEqual(len(pointers), 1)
            lead = pointers[0]
            self.assertEqual(lead["legacy_reference_id"], "legacy-religion")
            self.assertEqual(lead["topic_hint"], "topic:20")
            self.assertNotIn("claim_id", lead)
            self.assertNotIn("topic_id", lead)
            self.assertFalse(lead["verified"])
            self.assertFalse(lead["publication_authorized"])
            self.assertFalse(lead["source_read_authorized"])

    def test_tampered_handoff_rejected_before_parsing(self):
        with offline(), self.assertRaisesRegex(ValueError, "Handoff digest mismatch"):
            review(b"{}", b"{}", b"{}", target="a"*40, expected_handoff_sha="b"*64)

    def test_free_reference_policy_excludes_credentials_and_conditional_services(self):
        from source_registry import free_reference_access
        for source in ("wikipedia", "wikimedia_vi", "wikidata", "wikimedia_commons", "wikivoyage"):
            self.assertEqual(free_reference_access(source), "FREE_REFERENCE_CANDIDATE")
        for source in ("google_cse", "opentripmap", "geonames"):
            self.assertEqual(free_reference_access(source), "HOLD_CREDENTIAL_OR_BILLING_REVIEW")
        for source in ("open_meteo", "open_meteo_geocoding", "open_meteo_marine"):
            self.assertEqual(free_reference_access(source), "HOLD_COMMERCIAL_USE_TERMS")
        self.assertEqual(free_reference_access("unknown"), "HOLD_UNKNOWN_SOURCE_TERMS")
        self.assertEqual(free_reference_access("vietnam_tourism_database"), "HOLD_SOURCE_ACCESS_TERMS")

    def test_changed_endpoint_cannot_inherit_free_reference_classification(self):
        from source_registry import SOURCES, free_reference_access
        with patch.dict(SOURCES, {"wikipedia": {**SOURCES["wikipedia"],
                          "base_url": "https://example.invalid/paid"}}):
            self.assertNotEqual(free_reference_access("wikipedia"), "FREE_REFERENCE_CANDIDATE")


    def test_free_batch_deduplicates_and_stops_on_rate_limit(self):
        from qa.selfqa_free_reference_batch import plan, execute, CAP
        rows = [
            {"subject":"Hội An","domain":"MEDIA","entity_id":"dst:hoi-an",
             "case_id":str(i),"free_reference_candidates":["wikimedia_commons"]}
            for i in range(20)
        ] + [{"subject":"Huế","domain":"FESTIVAL","entity_id":"dst:hue",
              "case_id":"festival","free_reference_candidates":["wikipedia"]}]
        tasks = plan({"rows":rows})
        self.assertEqual(len(tasks), 2)
        self.assertEqual(len(tasks[0]["case_ids"]), 20)
        with offline(), patch("qa.selfqa_free_reference_batch.PublicProvider.get") as get:
            get.return_value = {"ok":False,"status_code":429}
            result = execute(tasks)
        self.assertEqual(result["attempted_calls"],1)
        self.assertEqual(result["stopped"],"PROVIDER_LIMIT_OR_UNAVAILABLE")
        self.assertEqual(result["verified"],0)
        get.assert_called_once()
        self.assertEqual(get.call_args.kwargs["max_attempts"],1)
        self.assertFalse(get.call_args.kwargs["follow_redirects"])

    def test_free_batch_keeps_search_results_as_unverified_leads(self):
        from qa.selfqa_free_reference_batch import plan, execute
        tasks = plan({"rows":[{"subject":"Huế","domain":"FESTIVAL","entity_id":"dst:hue",
                    "case_id":"1","free_reference_candidates":["wikipedia","google_cse"]},
                    {"subject":"Huế","domain":"WEATHER","entity_id":"dst:hue",
                    "case_id":"2","free_reference_candidates":["open_meteo"]}]})
        self.assertEqual(len(tasks),1)
        with offline():
            result=execute(tasks,collector=lambda task:{"ok":True,"status_code":200,
                "data":{"query":{"search":[{"pageid":1,"title":"Fixture"}]}}})
        self.assertEqual(result["results"][0]["leads"],[{"page_id":1,"title":"Fixture"}])
        self.assertEqual(result["verified"],0)
        self.assertEqual(result["score_delta"],0)

    def test_historical_pointers_require_current_exact_case_and_identity(self):
        from qa.selfqa_cross_engine_source_review import attach_historical_pointers
        from selfqa_research_queue import digest
        import json
        question = "Các mốc hình thành và biến đổi quan trọng của Hội An là gì?"
        cid = digest(json.dumps(["Hội An", "HISTORY", question], ensure_ascii=False).encode())
        failures = [{"entity_name": "Hội An", "expected_domain": "HISTORY", "query": question}]
        row = {"case_id": cid, "task_id": "r:test", "entity_id": "dst:hoi-an",
               "subject": "Hội An", "domain": "HISTORY", "lane": "STABLE_RESEARCH_REVIEW"}
        entry = {"subject": "Hội An", "domain": "HISTORY", "question": question,
                 "urls": ["https://whc.unesco.org/en/list/948"], "verified": False,
                 "publication_authorized": False}
        fixture = {"policy": "HISTORICAL_RESEARCH_POINTERS_ONLY", "publication_authorized": False,
                   "entries": [entry]}
        result = attach_historical_pointers(failures, [row], fixture)
        self.assertEqual(len(result), 1)
        self.assertFalse(result[0]["read_authorized"])
        self.assertFalse(result[0]["publication_authorized"])
        self.assertEqual(attach_historical_pointers(failures, [{**row, "entity_id": None}], fixture), [])
        self.assertEqual(attach_historical_pointers([], [row], fixture), [])
        self.assertEqual(attach_historical_pointers(failures,[row],{**fixture,
            "entries":[{**entry,"expected_entity_id":"qa:other"}]}), [])
        with self.assertRaises(ValueError):
            attach_historical_pointers(failures, [row], {**fixture, "entries": [{**entry, "verified": True}]})

    def test_historical_pointer_staging_is_held_and_idempotent(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from qa.selfqa_cross_engine_source_review import stage_historical_pointers
        row = {"case_id": "case", "entity_id": "dst:hoi-an", "subject": "Hội An",
               "domain": "HISTORY", "question": "Lịch sử Hội An?", "scope": "Phố cổ",
               "urls": ["https://whc.unesco.org/en/list/948"], "verified": False,
               "publication_authorized": False, "read_authorized": False}
        with offline(), TemporaryDirectory() as temp:
            result, ledger = stage_historical_pointers([row], "2026-12-12", Path(temp))
            self.assertEqual(len(ledger), 1)
            self.assertEqual(result[0]["replay_skipped"], 1)
            self.assertEqual(ledger[0]["publication_status"], "NOT_PUBLISHED")
            self.assertIsNone(ledger[0]["confidence"])
            self.assertEqual(stage_historical_pointers([row], "2026-12-12", Path(temp))[1], ledger)
            with self.assertRaises(ValueError):
                stage_historical_pointers([{**row, "read_authorized": True}], "2026-12-12", Path(temp))

    def test_historical_fact_candidates_are_scoped_held_and_replayed(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from qa.selfqa_cross_engine_source_review import stage_historical_fact_candidates
        row={"case_id":"fixture","task_id":"r:fixture","entity_id":"dst:hoi-an",
             "subject":"Hội An","domain":"HISTORY","question":"Lịch sử Hội An?",
             "scope":"Thương cảng lịch sử","verified":False,"publication_authorized":False,
             "read_authorized":False,
             "fact_candidates":[{"claim_index":1,"period":"fixture","fact":"Dữ kiện mẫu",
                 "source_url":"https://example.invalid/fixture","locator":"p1","access":"FULL_TEXT",
                 "verified":False,"publication_authorized":False}]}
        with offline(), TemporaryDirectory() as temp:
            result,ledger=stage_historical_fact_candidates([row],"2026-12-12",Path(temp))
            self.assertEqual(result[0]["state"],"HOLD_CURATOR_FACT_AND_SCOPE")
            self.assertEqual(ledger[0]["value_excerpt"]["description"],"Dữ kiện mẫu")
            self.assertEqual(ledger[0]["publication_status"],"NOT_PUBLISHED")
            self.assertEqual(result[0]["evidence_id"],ledger[0]["evidence_id"])
            for disposition,state in (("CHECK_EXISTING_REVIEWED_CLAIM","HOLD_EXISTING_CLAIM_COMPARISON"),
                                       ("HOLD_ORIGINAL_VISUAL_REVIEW","HOLD_ORIGINAL_VISUAL_REVIEW")):
                updated = {**row,"fact_candidates":[{**row["fact_candidates"][0],"review_disposition":disposition}]}
                packet,_ = stage_historical_fact_candidates([updated],"2026-12-12",Path(temp))
                self.assertEqual(packet[0]["state"],state)
                self.assertFalse(packet[0]["publication_authorized"])
            self.assertEqual(stage_historical_fact_candidates([row],"2026-12-12",Path(temp))[1],ledger)
            with self.assertRaises(ValueError):
                stage_historical_fact_candidates([{**row,"publication_authorized":True}],"2026-12-12",Path(temp))

    def test_food_proposals_are_exact_partial_and_idempotent(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from selfqa_research_queue import digest
        from qa.selfqa_cross_engine_source_review import stage_food_review
        fixture=json.loads(Path("qa/fixtures/selfqa_food_pointers_2026_12_12.json").read_text())
        self.assertEqual(len(fixture["entries"]),8)
        entry=fixture["entries"][0]
        question=entry["question"];subject=entry["subject"]
        cid=digest(json.dumps([subject,"FOOD",question],ensure_ascii=False).encode())
        failures=[{"entity_name":subject,"expected_domain":"FOOD","query":question}]
        row={"case_id":cid,"task_id":"qa:food","subject":subject,"domain":"FOOD",
             "entity_id":entry["expected_entity_id"],"lane":"STABLE_RESEARCH_REVIEW"}
        with offline(), TemporaryDirectory() as temp:
            out,stored=stage_food_review(failures,[row],fixture,Path(temp))
            self.assertEqual(len(stored),1)
            self.assertEqual(out[0]["evidence_id"],stored[0]["evidence_id"])
            self.assertFalse(out[0]["full_question_supported"])
            self.assertFalse(out[0]["publication_authorized"])
            self.assertEqual(stage_food_review(failures,[row],fixture,Path(temp)),(out,stored))
        with offline(), TemporaryDirectory() as temp:
            out,stored=stage_food_review(failures,[{**row,"entity_id":"qa:wrong"}],fixture,Path(temp))
            self.assertEqual(stored,[])
            self.assertTrue(all(r["state"]=="HOLD_EXACT_CASE_OR_IDENTITY_MISMATCH" for r in out))

    def test_candidate_comparison_requires_exact_subject_topic_and_current_claim(self):
        from qa.selfqa_cross_engine_source_review import compare_retained_candidates
        # Self-QA uses unittest without pytest installed. This synthetic
        # record is intentionally local to the test and never published.
        url="https://example.invalid/reviewed-claim"
        claim={"knowledge_id":"qa:withdrawal","entity_id":"dst:my-son","entity":"Mỹ Sơn",
               "domain":"HISTORY","topic_id":"topic:09","question":"Lịch sử Mỹ Sơn",
               "status":"VERIFIED","revision":1,"value":"Dữ kiện lịch sử giả lập dùng để kiểm tra thu hồi.",
               "sources":[url],"provenance":[{"source":"Fixture QA","url":url,"locator":"Section 1"}]}
        candidate={"case_id":"case","evidence_id":"evc:fixture","entity_id":claim["entity_id"],
                   "fact":claim["value"],"state":"HOLD_CURATOR_FACT_AND_SCOPE",
                   "verified":False,"publication_authorized":False}
        claim={**claim,"topic_id":"topic:09"}
        # Keep the reviewed fixture provenance's scope unchanged.
        claim["provenance"]=[{**p,"topic_id":"topic:09"} for p in claim["provenance"]]
        rows=compare_retained_candidates([candidate],[],[claim])
        self.assertEqual(rows[0]["state"],"EXACT_TEXT_REVIEW_HINT")
        self.assertFalse(rows[0]["full_question_supported"])
        self.assertFalse(rows[0]["publication_authorized"])
        self.assertEqual(compare_retained_candidates([{**candidate,"fact":"Khác cách diễn đạt"}],[],[claim])[0]["state"],
                         "HOLD_COMPARE_SCOPE_AND_WORDING")
        self.assertEqual(compare_retained_candidates([{**candidate,"entity_id":"qa:other"}],[],[claim])[0]["state"],
                         "HOLD_NO_CURRENT_APPROVED_SUBJECT_TOPIC")
        self.assertEqual(compare_retained_candidates([candidate],[],[{**claim,"status":"REVOKED"}])[0]["state"],
                         "HOLD_NO_CURRENT_APPROVED_SUBJECT_TOPIC")
        self.assertEqual(compare_retained_candidates([], [candidate], [claim])[0]["state"],
                         "HOLD_NO_CURRENT_APPROVED_SUBJECT_TOPIC")

if __name__ == "__main__":
    unittest.main()
