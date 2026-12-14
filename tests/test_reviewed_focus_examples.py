import unittest
import json
from pathlib import Path
from copy import deepcopy
from answer_focus import reviewed_focus_examples

ROOT=Path(__file__).resolve().parents[1]
RECEIPT=json.loads((ROOT/"data/response_focus_examples_v1.json").read_text(encoding="utf-8"))
BASE=json.loads((ROOT/"data/knowledge_base.json").read_text(encoding="utf-8"))
QUERY="Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm?"

class ReviewedFocusExamples(unittest.TestCase):
    def setUp(self):
        self.row=RECEIPT["records"][0]
        self.item=next(x for x in BASE["entries"] if x["id"]==self.row["record_id"])
        self.places=[{"entity_id":self.row["entity_id"]}]
    def test_all_pinned_examples_match_existing_reviewed_source(self):
        for row in RECEIPT["records"]:
            item=next(x for x in BASE["entries"] if x["id"]==row["record_id"])
            self.assertEqual(reviewed_focus_examples(QUERY,"ARCHITECTURE",[{"entity_id":row["entity_id"]}],[item]),[row["record_id"]])
    def test_reject_wrong_entity(self):
        self.assertEqual(reviewed_focus_examples(QUERY,"ARCHITECTURE",[{"entity_id":"other"}],[self.item]),[])
    def test_reject_changed_text_or_source(self):
        for key,value in [("summary","Mô tả khác."),("source_urls",[]),("status","REFERENCE"),("verification_scope","UNKNOWN"),("source_type","editorial_reference")]:
            item=deepcopy(self.item)
            item[key]=value
            self.assertEqual(reviewed_focus_examples(QUERY,"ARCHITECTURE",self.places,[item]),[])
    def test_no_implicit_focus(self):
        self.assertEqual(reviewed_focus_examples("Giới thiệu kiến trúc","ARCHITECTURE",self.places,[self.item]),[])
    def test_no_cross_subject_match(self):
        self.assertEqual(reviewed_focus_examples(QUERY,"ARCHITECTURE",self.places+[{"entity_id":"other"}],[self.item]),[])
    def test_no_new_claim_or_publication(self):
        self.assertEqual(RECEIPT["policy"],"EXAMPLES_ONLY_NO_PUBLICATION_OR_COMPLETENESS_UPGRADE")
        self.assertTrue(all(x["review_status"]=="SOURCE_SUPPORTED_FOCUS_EXAMPLE_ONLY" for x in RECEIPT["records"]))
if __name__=="__main__":
    unittest.main()
