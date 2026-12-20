import unittest
import json
from pathlib import Path
from copy import deepcopy
from tempfile import TemporaryDirectory
from unittest.mock import patch
from answer_focus import reviewed_focus_examples

ROOT=Path(__file__).resolve().parents[1]
# Synthetic inputs exercise the same pinned entity, text and source checks
# without reintroducing the removed historical receipt or knowledge base.
RECEIPT={"version":"1.0","policy":"EXAMPLES_ONLY_NO_PUBLICATION_OR_COMPLETENESS_UPGRADE","records":[
    {"record_id":"qa:focus:"+str(i),"entity_id":"qa:entity:"+str(i),
     "destination":"QA fixture "+str(i),"source_url":"https://example.invalid/focus/"+str(i),
     "reviewed_text":"Synthetic scoped architecture fixture "+str(i),
     "focus":"ARCHITECTURE_DISTINCTION","review_status":"SOURCE_SUPPORTED_FOCUS_EXAMPLE_ONLY"}
    for i in range(8)]}
BASE={"entries":[{"id":row["record_id"],"entity_id":row["entity_id"],
    "destination":row["destination"],"summary":row["reviewed_text"],
    "source_urls":[row["source_url"]],"status":"VERIFIED","domain":"ARCHITECTURE",
    "source_type":"curated_official_reference",
    "verification_scope":"PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY"} for row in RECEIPT["records"]]}
QUERY="Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm?"

class ReviewedFocusExamples(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path=Path(directory.name)/"receipt.json"
        self.path.write_text(json.dumps(RECEIPT),encoding="utf-8")
        p=patch("answer_focus._focus_receipt_path",return_value=self.path)
        p.start()
        self.addCleanup(p.stop)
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
    def test_missing_or_corrupt_receipt_never_confirms(self):
        self.path.unlink()
        self.assertEqual(reviewed_focus_examples(QUERY,"ARCHITECTURE",self.places,[self.item]),[])
        self.path.write_text("{",encoding="utf-8")
        self.assertEqual(reviewed_focus_examples(QUERY,"ARCHITECTURE",self.places,[self.item]),[])
    def test_packaged_receipt_is_empty(self):
        actual=json.loads((ROOT/"data/response_focus_examples_v1.json").read_text(encoding="utf-8"))
        self.assertEqual(actual["policy"],RECEIPT["policy"])
        self.assertEqual(actual["records"],[])
    def test_no_new_claim_or_publication(self):
        self.assertEqual(RECEIPT["policy"],"EXAMPLES_ONLY_NO_PUBLICATION_OR_COMPLETENESS_UPGRADE")
        self.assertTrue(all(x["review_status"]=="SOURCE_SUPPORTED_FOCUS_EXAMPLE_ONLY" for x in RECEIPT["records"]))
if __name__=="__main__":
    unittest.main()
