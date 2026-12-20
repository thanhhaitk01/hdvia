"""Exercise draft handoff with synthetic, reviewed test claims offline."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from guide_narration_engine import prepare_narration_packet, review_narration_candidate

ROOT=Path(__file__).resolve().parents[1]

def sample():
    from test_knowledge_publication_regressions import reviewed_claim
    return [reviewed_claim(knowledge_id=f"qa:narration:{i}", entity_id="qa:narration:site",
                           topic_id=topic, value=f"Dữ kiện thuyết minh thử nghiệm {i}.",
                           publication_status="APPROVED_FOR_PUBLICATION", revision=1)
            for i, topic in enumerate(("topic:09", "topic:27", "topic:26"))]

def prepare(rows):
    return prepare_narration_packet(rows,entity_id="qa:narration:site",
                                    mode="ON_SITE",output_format="ARTICLE")

def exact(packet):
    return [{"id":r["id"],"text":r["text"]} for r in packet["claims"]]

class NarrationPacketTests(unittest.TestCase):
    def test_synthetic_reviewed_packet_exact_replay(self):
        rows=sample()
        self.assertGreaterEqual(len(rows),3)
        packet=prepare(rows)
        before=deepcopy(rows)
        result=review_narration_candidate(packet,exact(packet),current_rows=rows)
        self.assertEqual(result["state"],"EXACT_FACTS_ONLY")
        self.assertEqual(rows,before)
        self.assertFalse(result["semantic_verified"])
        self.assertFalse(result["publication_authorized"])
        self.assertEqual(result["external_calls"],0)
        self.assertEqual(prepare(list(reversed(rows))),packet)
    def test_synthetic_paraphrase_held(self):
        rows=sample();packet=prepare(rows);draft=exact(packet)
        draft[0]["text"]="Theo tư liệu, "+draft[0]["text"]
        result=review_narration_candidate(packet,draft,current_rows=rows)
        self.assertEqual(result["state"],"HOLD_SEMANTIC_REVIEW")
        self.assertFalse(result["publication_authorized"])
    def test_new_revision_invalidates_prior_packet(self):
        rows=sample();packet=prepare(rows)
        changed=deepcopy(rows);changed[0]["revision"]+=1
        self.assertEqual(review_narration_candidate(packet,exact(packet),current_rows=changed)["state"],
                         "HOLD_PACKET_SCOPE_OR_REVISION")
    def test_withdrawn_claim_invalidates_packet(self):
        rows=sample();packet=prepare(rows)
        rows[0]["status"]="REVOKED"
        self.assertEqual(review_narration_candidate(packet,exact(packet),current_rows=rows)["state"],
                         "HOLD_PACKET_SCOPE_OR_REVISION")
    def test_forged_packet_rejected(self):
        rows=sample();packet=prepare(rows)
        packet["claims"][0]["text"]="Nội dung không có trong nguồn."
        self.assertEqual(review_narration_candidate(packet,exact(packet),current_rows=rows)["state"],
                         "HOLD_PACKET_SCOPE_OR_REVISION")
    def test_missing_or_unknown_claim_not_approved(self):
        rows=sample();packet=prepare(rows);draft=exact(packet)
        self.assertEqual(review_narration_candidate(packet,draft[:-1],current_rows=rows)["state"],"REJECT_MISSING_FACT")
        draft[0]["id"]="unknown"
        self.assertEqual(review_narration_candidate(packet,draft,current_rows=rows)["state"],"REJECT_UNKNOWN_OR_DUPLICATE")
    def test_cross_entity_and_duplicate_rejected(self):
        rows=sample();changed=deepcopy(rows);changed[0]["entity_id"]="different"
        for bad in (changed,rows+[rows[0]]):
            with self.assertRaises(ValueError): prepare(bad)
    def test_candidate_and_unapproved_records_rejected(self):
        for key,value in (("status","CANDIDATE"),("publication_status","REVIEW_REQUIRED"),("revision",0)):
            rows=sample();rows[0][key]=value
            with self.assertRaises(ValueError): prepare(rows)
if __name__=="__main__":
    unittest.main()
