
import json
import unittest
from pathlib import Path
from answer_focus import reviewed_focus_examples
from knowledge_layer import exact_place_claims
ROOT=Path(__file__).resolve().parents[1]
IDS={"ha-architecture-restoration","hanoi-architecture-layered","dalat-architecture-station-roofs","hcm-architecture-cityhall-layers"}
class ArchitectureSupplementTests(unittest.TestCase):
    def test_four_source_bound_examples_retrievable(self):
        kb=json.loads((ROOT/"data/knowledge_base.json").read_text(encoding="utf-8"))
        receipt=json.loads((ROOT/"data/response_focus_examples_v1.json").read_text(encoding="utf-8"))
        rows=[r for r in receipt["records"] if r["record_id"] in IDS]
        self.assertEqual({r["record_id"] for r in rows},IDS)
        for row in rows:
            matches=[r for r in exact_place_claims([row["destination"]]) if r.get("id")==row["record_id"]]
            self.assertEqual(len(matches),1)
            self.assertEqual(reviewed_focus_examples("Kiến trúc nào dễ bị hiểu sai?","ARCHITECTURE",
                             [{"entity_id":row["entity_id"]}],matches),[row["record_id"]])
            item=matches[0]
            self.assertEqual(item["verification_scope"],"PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY")
            self.assertFalse(item["release_source_review"]["independent_multi_source"])
        self.assertEqual(kb["source_review"]["formal_acceptance"],"PENDING_RELEASE_REVIEW")
    def test_scoped_architecture_claims_reach_typed_inventory(self):
        from knowledge_layer import load_typed_claims
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        from unittest.mock import patch
        import os
        with offline(),patch.dict(os.environ,FLAGS):
            claims = {r["knowledge_id"]:r for r in load_typed_claims()}
        for entity, marks in (("dst:ha-noi", ("Đoan Môn", "18 Hoàng Diệu")),
                              ("dst:hue", ("Hoàng thành", "Tử Cấm thành"))):
            claim = claims[f"typed-v3:{entity}:topic:27"]
            self.assertEqual(claim["entity_id"], entity)
            self.assertEqual(claim["topic_id"], "topic:27")
            self.assertTrue(all(mark in claim["value"] for mark in marks))
            self.assertEqual(len(claim["sources"]), 2)
            self.assertTrue(all(r["source"] == "Cục Di sản văn hóa" for r in claim["provenance"]))
    def test_scoped_architecture_consumed_by_real_answers(self):
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        from unittest.mock import patch
        import os
        cases = (("Kiến trúc Hà Nội", "dst:ha-noi", "Đoan Môn"),
                 ("Kiến trúc Huế", "dst:hue", "Tử Cấm thành"))
        with offline(),patch.dict(os.environ,FLAGS):
            engine = ConversationIntelligenceEngine()
            for query, entity, mark in cases:
                with self.subTest(query=query):
                    result = engine.answer(query,allow_inline_research=False)
                    cid = f"typed-v3:{entity}:topic:27"
                    self.assertIn(mark, result["answer"])
                    self.assertTrue(any(r.get("entity_id")==entity and
                        r.get("claim_key")=="topic:27" and cid in (r.get("claim_ids") or [])
                        and r.get("source_urls") for r in result.get("knowledge_evidence",[])))
    def test_three_additional_architecture_scopes(self):
        from knowledge_layer import load_typed_claims
        from knowledge_claims import has_public_evidence
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        from unittest.mock import patch
        import os
        with offline(),patch.dict(os.environ,FLAGS):
            rows = {r["knowledge_id"]:r for r in load_typed_claims()}
        for eid, markers in (("dst:hoi-an", ("Chùa Cầu", "Lai Viễn kiều")),
                             ("dst:da-nang", ("Huyền Không", "ma nhai")),
                             ("adm:79", ("A1", "1909"))):
            row = rows[f"typed-v3:{eid}:topic:27"]
            self.assertTrue(has_public_evidence(row))
            self.assertEqual(row["entity_id"],eid)
            self.assertEqual(row["topic_id"],"topic:27")
            self.assertTrue(all(m in row["value"] for m in markers))
    def test_no_completeness_upgrade(self):
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        from unittest.mock import patch
        import os
        with offline(),patch.dict(os.environ,FLAGS):
            result=ConversationIntelligenceEngine().answer("Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm tại Đà Lạt?",allow_inline_research=False)
        self.assertNotEqual(result.get("data_status"),"VERIFIED")
        self.assertIn("chưa đủ căn cứ",result["answer"].lower())
if __name__=="__main__":
    unittest.main()
