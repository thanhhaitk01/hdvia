"""Synthetic end-to-end contracts. No provider access or persistence."""
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256

from evidence_engine import EvidenceEngine
from guide_structure import guide_delivery_review
from qa.hybrid_review_search import ReviewIndex
from test_phase2_narration import answer, claim, subject

NOW=datetime(2026,12,30,tzinfo=timezone.utc)


class FullChainRecoveryTests(unittest.TestCase):
    def test_copied_document_across_different_urls_does_not_verify(self):
        digest=sha256(b"synthetic complete source document").hexdigest()
        base={"claim_key":"history","value":"Dữ kiện mẫu.", "confidence":.95}
        rows=[{**base,"source":"wikipedia","url":"https://example.invalid/a"},
              {**base,"source":"rest_countries","url":"https://other.invalid/b"}]
        for i in range(34):
            with self.subTest(province=i):
                for row in rows:
                    row["entity_id"]=f"qa:province-{i}"
                    row["raw_document_sha256"]=digest
                result=EvidenceEngine().assess(rows,"HISTORY",now=NOW)
                self.assertEqual(result["status"],"CANDIDATE")
                self.assertEqual(result["source_families"],1)
                # Matching short claim text or arbitrary excerpt fingerprints
                # is not proof that the source documents are identical.
                for row in rows:
                    row.pop("raw_document_sha256")
                    row["content_sha256"]=digest
                self.assertEqual(EvidenceEngine().assess(rows,"HISTORY",now=NOW)["status"],"VERIFIED")

    def test_scoped_contextual_review_has_no_cross_entity_topic_or_year(self):
        rows=[]
        for i in range(34):
            p=subject(f"province-{i}",f"Địa phương mẫu {i}")
            for facet,year,key in (("topic:09",1900,"right"),("topic:09",1910,"year"),
                                   ("topic:18",1900,"topic"),("topic:09",None,"unknown")):
                rows.append(claim(p,f"{i}-{key}",facet,"Tài liệu mẫu chép kỹ thuật khắc chìm.",
                                  publication_authorized=True,event_year=year))
        index=ReviewIndex(rows,now=NOW)
        for i in range(34):
            for method in ("bm25","hybrid","conceptual"):
                hits=index.search("kỹ thuật khắc chìm",entity_ids={f"qa:province-{i}"},
                                  topic_ids={"topic:09"},event_years={1900},method=method)
                with self.subTest(province=i,method=method):
                    self.assertEqual([h.knowledge_id for h in hits],[f"qa:{i}-right"])
                    self.assertTrue(all(h.review_only and not h.publication_authorized for h in hits))
        self.assertFalse(index.search("khắc chìm",entity_ids={"qa:province-0"},topic_ids=set()))
        self.assertFalse(index.search("khắc chìm",entity_ids={"qa:province-0"},event_years={2000}))

    def test_contextual_shadow_integration_without_affecting_primary(self):
        from unittest.mock import patch
        from qa.retrieval_diagnostics import _hybrid_leads, inventory_context
        p=subject("right","Bến Mẫu")
        other=subject("wrong","Bến Mẫu")
        rows=[claim(p,"ok","topic:09","Mẫu ghi nhận kỹ thuật khắc chìm.",publication_authorized=True),
              claim(p,"wrong-topic","topic:18","Mẫu ghi nhận kỹ thuật khắc chìm.",publication_authorized=True),
              claim(other,"wrong-id","topic:09","Mẫu ghi nhận kỹ thuật khắc chìm.",publication_authorized=True)]
        rec={"entities":[p],"ambiguities":[],"unresolved_specific":[]}
        with inventory_context(), patch("qa.frozen_answer_scope.stopped_review_enabled",return_value=True), \
             patch("qa.frozen_answer_scope.review_claims",return_value={r["knowledge_id"]:r for r in rows}), \
             patch("knowledge_recognition.recognize",return_value=rec):
            unscoped=_hybrid_leads("kỹ thuật khắc chìm",NOW)
            scoped=_hybrid_leads("kỹ thuật khắc chìm",NOW,topics=["topic:09"])
            self.assertEqual(unscoped["candidates"],scoped["candidates"])
            self.assertEqual(unscoped["shadow_candidates"],scoped["shadow_candidates"])
            self.assertEqual(len(scoped["contextual_candidates"]),1)
            self.assertEqual(scoped["contextual_candidates"][0]["identity_scope"],"SAME_ID")
            self.assertEqual(scoped["contextual_candidates"][0]["topic"],"topic:09")
            self.assertFalse(scoped["score_effect"])

    def test_longform_missing_and_depth_worklist_from_actual_answer(self):
        p=subject("depth","Bến Mẫu")
        q="Soạn lời thuyết minh sinh động 30 phút về lịch sử và văn hóa Bến Mẫu"
        a=claim(p,"depth-a","topic:09","Biên bản mẫu ghi lại việc khai trương bến vào năm 1919.")
        result,report=answer(q,[p],[a],via_conversation=True)
        review=guide_delivery_review(q,["script"],result)
        plan=review["depth_worklist"]
        self.assertEqual({x["lane"] for x in plan["scopes"]},{"SOURCE_DISCOVERY_REVIEW","DEPTH_RESEARCH_REVIEW"})
        self.assertEqual(plan["missing_units"],report["duration_target"]["missing_units"])
        self.assertEqual(sum(x["estimated_depth_units"] for x in plan["scopes"]),plan["missing_units"])
        self.assertEqual(plan["scopes"][0]["topic_id"],"topic:18")
        self.assertTrue(all(x["review_only"] and not x["execution_authorized"] and
                            not x["publication_authorized"] and not x["source_read_authorized"] for x in plan["scopes"]))
        tampered=deepcopy(result)
        tampered["cognition"]["guide_quality"]["facet_gaps"][0]["entity_id"]="qa:other"
        self.assertNotIn("depth_worklist",guide_delivery_review(q,["script"],tampered))
        tampered=deepcopy(result)
        tampered["cognition"]["guide_quality"]["facet_gaps"][0]["facet"]="topic:22"
        self.assertNotIn("depth_worklist",guide_delivery_review(q,["script"],tampered))
        tampered=deepcopy(result)
        tampered["cognition"]["guide_quality"]["rendered_claims"][0]["paragraph_sha256"]="0"*64
        self.assertNotIn("depth_worklist",guide_delivery_review(q,["script"],tampered))

    def test_reconcile_depth_requests_against_exact_reviewed_inventory(self):
        from guide_depth_plan import reconcile_worklists
        p=subject("reconcile","Bến Mẫu")
        q="Soạn lời thuyết minh sinh động 30 phút về lịch sử và văn hóa Bến Mẫu"
        a=claim(p,"hist","topic:09","Tư liệu mẫu kể về một sự kiện.")
        r,_=answer(q,[p],[a],via_conversation=True)
        plan=guide_delivery_review(q,["script"],r)["depth_worklist"]
        existing=claim(p,"culture","topic:18","Tư liệu mẫu mô tả nét văn hóa.")
        unrelated=claim(subject("other","Đồi Mẫu"),"other","topic:18","Không cùng địa phương.")
        work=reconcile_worklists([plan,plan],[a,existing,unrelated],now=NOW)
        self.assertEqual(len(work),2)
        self.assertEqual(work[0]["lane"],"EXISTING_SOURCE_SCOPE_REVIEW")
        self.assertEqual(work[0]["observations"],2)
        self.assertEqual(work[0]["estimated_depth_units_max"],plan["scopes"][0]["estimated_depth_units"])
        work=reconcile_worklists([plan],[a,unrelated,{**existing,"status":"REVOKED"}],now=NOW)
        self.assertEqual(work[0]["lane"],"SOURCE_DISCOVERY_REVIEW")

    def test_no_facts_and_all_facets_present_are_distinguished(self):
        p=subject("depth-empty","Bến Mẫu")
        q="Soạn lời thuyết minh sinh động 60 phút về lịch sử Bến Mẫu"
        no_data,_=answer(q,[p],[],via_conversation=True)
        plan=guide_delivery_review(q,["script"],no_data)["depth_worklist"]
        self.assertEqual([x["lane"] for x in plan["scopes"]],["SOURCE_DISCOVERY_REVIEW"])
        with_data,_=answer(q,[p],[claim(p,"one","topic:09","Tài liệu mẫu mô tả một sự kiện.")],via_conversation=True)
        plan=guide_delivery_review(q,["script"],with_data)["depth_worklist"]
        self.assertEqual([x["lane"] for x in plan["scopes"]],["DEPTH_RESEARCH_REVIEW"])

    def test_editorial_lane_is_not_a_source_request(self):
        from guide_depth_plan import depth_worklist
        report={"requested_facets":2,"spoken_facets":1,
                "rendered_claims":[{"entity_id":"qa:a","facet":"topic:09","claim_ids":["qa:1"]}],
                "facet_gaps":[{"entity_id":"qa:a","facet":"topic:18","reason":"SUPPORTED_NOT_RENDERED"}]}
        p=depth_worklist(report,[{"entity_id":"qa:a"}],target={"state":"BELOW_TARGET","target_seconds":1800,"missing_units":17},trace_valid=True)
        self.assertEqual(p["scopes"][0]["lane"],"EDITORIAL_RECOVERY_REVIEW")
        self.assertEqual(sum(x["estimated_depth_units"] for x in p["scopes"]),17)
        self.assertIsNone(depth_worklist(report,[{"entity_id":"qa:a"}],target={"state":"FIT_ESTIMATE","target_seconds":1800,"missing_units":0},trace_valid=True))


if __name__=="__main__":
    unittest.main()
