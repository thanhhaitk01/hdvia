import unittest
from unittest.mock import patch
from qa.selfqa_integrated_intelligence import load_parent_receipt, FollowupCollector
from knowledge_cognition import plan_query
from evidence_engine import EvidenceEngine

class IntegratedIntelligenceTests(unittest.TestCase):
    def test_detailed_overview_expands_beyond_balanced(self):
        entity={"entity_id":"qa:p","name":"Địa danh mẫu","is_geographic":True,"entity_type":"DESTINATION"}
        rec={"entities":[entity],"purpose":"LOOKUP","mention_spans":[{"start":4,"end":7}]}
        with patch("knowledge_cognition._typed_index",return_value=(frozenset(),{})):
            plan=plan_query("Giới thiệu chi tiết về Địa danh mẫu",rec,"DESTINATION")
        self.assertEqual(plan["answer_depth"],"DETAILED")
        self.assertIn("topic:16",plan["topics"])
        self.assertEqual(len(plan["jobs"]),10)

    def test_receipt_tampering_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"digest"):
            load_parent_receipt(b"{}")

    def test_rights_metadata_does_not_verify_pixels_or_other_questions(self):
        meta={"source_url":"https://commons.wikimedia.org/wiki/File:Fixture.jpg",
              "filename":"Fixture.jpg","license":"CC BY 4.0","artist":"Fixture",
              "file_sha1":"a"*40}
        parent={"media_candidates":[meta]}
        task={"question_id":"q","entity":"Địa danh mẫu","entity_id":"qa:p",
              "domain":"MEDIA","question":"Giấy phép ảnh?"}
        collector=FollowupCollector({"q":{"parent":parent,"focus":"giấy phép ảnh là gì?"}})
        result=collector.collect(task)
        self.assertEqual(len(result["observations"]),1)
        self.assertNotEqual(EvidenceEngine().assess(result["observations"],"MEDIA")["status"],"VERIFIED")
        collector.parents["q"]["focus"]="ảnh có đúng địa điểm không?"
        self.assertEqual(collector.collect(task)["observations"],[])

if __name__=="__main__":
    unittest.main()
