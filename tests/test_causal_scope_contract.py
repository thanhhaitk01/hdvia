
import unittest
from unittest.mock import patch
from answer_focus import explicit_causal_request, CAUSAL_GAP
from knowledge_cognition import synthesize

class CausalScopeTests(unittest.TestCase):
    def test_accented_plain_and_mixed(self):
        for q in ("Vì sao Hội An có giá trị văn hóa?", "Tai sao Hội An nổi tiếng?",
                  "phan tich nguyên nhân hình thành Hội An"):
            self.assertTrue(explicit_causal_request(q,"CULTURE"))
    def test_noncausal_and_unrelated_tasks(self):
        self.assertFalse(explicit_causal_request("Không cần nêu nguyên nhân","HISTORY"))
        self.assertFalse(explicit_causal_request("Tái sao Hội An","HISTORY"))
        self.assertFalse(explicit_causal_request("Vì sao mưa?","WEATHER"))
        self.assertFalse(explicit_causal_request("Vì sao","HISTORY"))
    def test_synthesis_with_verified_background_is_not_complete(self):
        entity={"entity_id":"qa:site","name":"Điểm mẫu","entity_type":"DESTINATION"}
        plan={"action":"LOOKUP","topics":["topic:09"],"scope_mode":"SHARED","duration_minutes":None,
              "causal_scope_gap":True,"jobs":[{"entity":entity,"facet":"topic:09","label":"Lịch sử","strict":True}]}
        fact={"slot":"history","value":"Dữ kiện lịch sử đã đối chiếu.","event_year":None,
              "claim_ids":["qa:claim"],"source_urls":["https://example.invalid/qa"],"source":"QA"}
        with patch("knowledge_cognition._typed_index",return_value=(None,{})), \
             patch("knowledge_cognition.collect_facet",return_value=([fact],[])), \
             patch("knowledge_sync_engine.confirm_cognition_selection",return_value=True):
            result=synthesize(plan)
            self.assertEqual(result["data_status"],"PARTIAL")
            self.assertFalse(result["cognition"]["complete"])
            self.assertEqual(result["answer_scope_gaps"],[CAUSAL_GAP])
            self.assertIn("chưa đủ căn cứ để giải thích trực tiếp",result["answer"])
            self.assertIn(fact["value"],result["answer"])
            self.assertEqual(result["knowledge_evidence"][0]["claim_ids"],["qa:claim"])
            # Noncausal retrieval keeps its original completeness contract.
            plan["causal_scope_gap"]=False
            result=synthesize(plan)
            self.assertEqual(result["data_status"],"VERIFIED")
            self.assertTrue(result["cognition"]["complete"])
    def test_specialist_explanation_dispatch_unchanged(self):
        with patch("knowledge_cognition._synthesize_explanation",return_value={"data_status":"VERIFIED"}) as run:
            result=synthesize({"action":"EXPLAIN","causal_scope_gap":True})
        self.assertEqual(result["data_status"],"VERIFIED")
        run.assert_called_once()
if __name__=="__main__":
    unittest.main()
