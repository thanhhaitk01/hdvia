import unittest
from cognitive_evidence_bridge import reviewed_explanation_key, typed_review


def result(status="AVAILABLE", *, topic="topic:09", action="LOOKUP"):
    return {"data_status":"VERIFIED","cognition":{"action":action,"total":1,"complete":True,
        "coverage":[{"entity_id":"poi:1","topic_id":topic,"status":status,"conflict_count":0}]},
        "knowledge_evidence":[{"entity_id":"poi:1","claim_key":topic,"fact":"Reviewed excerpt",
            "source":"HDVIA Verified Knowledge Warehouse","claim_ids":["claim:1"],"source_urls":["https://example.org/source"]}]}

class CandidateTests(unittest.TestCase):
    def test_paraphrase_only_if_reviewed(self):
        self.assertEqual(reviewed_explanation_key("Tại sao hình thành?", ["phan tich nguyen nhan hinh thanh"]), "phan tich nguyen nhan hinh thanh")
        self.assertIsNone(reviewed_explanation_key("Tại sao biến mất?", ["phan tich nguyen nhan hinh thanh"]))
    def test_complete(self):
        a=typed_review(result()); self.assertEqual(a["status"],"TRACEABLE_SCOPE"); self.assertFalse(a["verified_truth"])
    def test_wrong_entity(self):
        r=result(); r["knowledge_evidence"][0]["entity_id"]="poi:2"; self.assertEqual(typed_review(r)["matrix"][0]["state"],"SOURCE_UNCONFIRMED")
    def test_wrong_topic(self):
        r=result(); r["knowledge_evidence"][0]["claim_key"]="topic:18"; self.assertEqual(typed_review(r)["status"],"NEEDS_REVIEW")
    def test_conflict(self):
        r=result("PARTIAL_CONFLICT"); a=typed_review(r); self.assertEqual(a["matrix"][0]["state"],"CONFLICT"); self.assertEqual(a["learning_candidates"][0]["publication_policy"],"REVIEW_REQUIRED")
    def test_missing_source(self):
        r=result(); r["knowledge_evidence"][0]["source_urls"]=[]; self.assertEqual(typed_review(r)["status"],"NEEDS_REVIEW")
    def test_causal_annotation_required(self):
        r=result("PARTIAL",topic="explanation",action="EXPLAIN"); e=r["knowledge_evidence"][0]; e["claim_key"]="topic:09"
        self.assertEqual(typed_review(r)["matrix"][0]["state"],"SOURCE_UNCONFIRMED")
        e.update(claim_slot="CAUSE",target_key="reviewed:phenomenon"); self.assertEqual(typed_review(r)["matrix"][0]["state"],"PARTIAL_TRACEABLE")
    def test_relation_requires_matching_pair(self):
        r=result("PARTIAL",topic="relation",action="RELATION"); r["cognition"]["coverage"][0]["related_entity_id"]="poi:2"
        e=r["knowledge_evidence"][0]; e.update(claim_key="topic:09",related_entity_id="poi:3",relation_type="HISTORICAL_ASSOCIATION")
        self.assertEqual(typed_review(r)["matrix"][0]["state"],"SOURCE_UNCONFIRMED")
        e["related_entity_id"]="poi:2"; self.assertEqual(typed_review(r)["matrix"][0]["state"],"PARTIAL_TRACEABLE")
    def test_partial_never_full(self):
        r=result(); r["data_status"]="PARTIAL"; self.assertEqual(typed_review(r)["status"],"NEEDS_REVIEW")
    def test_duplicate_cannot_inflate(self):
        r=result(); r["cognition"]["coverage"]*=2; r["cognition"]["total"]=2; self.assertEqual(typed_review(r)["status"],"NEEDS_REVIEW")
    def test_no_cognition(self):
        self.assertEqual(typed_review({})["status"],"NOT_APPLICABLE")
    def test_multiple_facets(self):
        r=result(); r["cognition"]["coverage"].append({"entity_id":"poi:1","topic_id":"topic:18","status":"MISSING"}); r["cognition"]["total"]=2
        a=typed_review(r); self.assertEqual([x["state"] for x in a["matrix"]],["TRACEABLE","MISSING"]); self.assertEqual(len(a["learning_candidates"]),1)
    def test_malformed_matrix_cannot_pass(self):
        r=result(); r["cognition"]["coverage"].append(None)
        self.assertEqual(typed_review(r)["status"],"NEEDS_REVIEW")
if __name__=="__main__": unittest.main()
