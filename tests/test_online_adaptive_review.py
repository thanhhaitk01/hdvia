"""Bounded live review contracts; no network or production DB."""
from datetime import date
from unittest import TestCase
from unittest.mock import Mock
from test_adaptive_training_engine import claim
from online_adaptive_review import review, valid_receipt, select_cases, MAX_CASES
from learning_recheck import reviewed_answer
from qa.adaptive_training import Manifest

SHA="a"*40
SLOT=date(2026,12,30).toordinal()
def rows():
    return [claim(i,"entity:"+str(i)) for i in range(120)]
def answer_for(row_list):
    lookup={r["question"]:r for r in row_list}
    return lambda q: {"ok":True,**reviewed_answer(lookup[q])}

class OnlineAdaptiveReviewTests(TestCase):
    def test_unique_cases_and_sealed_holdout(self):
        source=rows()
        picked=select_cases(source,SLOT,MAX_CASES)
        self.assertEqual(len(picked),MAX_CASES)
        self.assertEqual(len({r["entity_id"] for r in picked}),MAX_CASES)
        self.assertEqual({Manifest.split(r["entity_id"]) for r in picked},{"development","acceptance"})
        self.assertNotEqual([r["knowledge_id"] for r in picked],
                            [r["knowledge_id"] for r in select_cases(source,SLOT+1,MAX_CASES)])
    def test_real_receipt_has_no_fact_text(self):
        source=rows()
        result=review(sha=SHA,expected_sha=SHA,approved_rows=source,answer=answer_for(source),
                      enabled=lambda:True,slot=SLOT,limit=MAX_CASES)
        self.assertTrue(valid_receipt(result,SHA,MAX_CASES))
        self.assertEqual(result["evaluated"],MAX_CASES)
        self.assertEqual(result["totals"]["PASS"],MAX_CASES)
        self.assertEqual(result["development_worklist"],[])
        self.assertNotIn(source[0]["value"],str(result))
        self.assertFalse(result["publication_authorized"])
    def test_failed_holdout_never_enters_review_worklist(self):
        source=rows()
        result=review(sha=SHA,expected_sha=SHA,approved_rows=source,
                      answer=lambda q:{"ok":True,"data_status":"UNKNOWN"},enabled=lambda:True,
                      slot=SLOT,limit=MAX_CASES)
        self.assertTrue(valid_receipt(result,SHA,MAX_CASES))
        self.assertEqual(result["totals"]["GAP"],MAX_CASES)
        ids={r["knowledge_id"]:r for r in source}
        for row in result["development_worklist"]:
            self.assertEqual(Manifest.split(ids[row["claim_id"]]["entity_id"]),"development")
            self.assertFalse(row["source_collection_authorized"])
    def test_stop_and_wrong_sha_fail_closed(self):
        answer=Mock()
        self.assertFalse(review(sha=SHA,expected_sha="b"*40,approved_rows=rows(),answer=answer,
                               enabled=lambda:True,slot=SLOT)["ok"])
        self.assertFalse(review(sha=SHA,expected_sha=SHA,approved_rows=rows(),answer=answer,
                               enabled=lambda:False,slot=SLOT)["ok"])
        answer.assert_not_called()
    def test_forged_receipt_rejected(self):
        source=rows()
        result=review(sha=SHA,expected_sha=SHA,approved_rows=source,answer=answer_for(source),
                      enabled=lambda:True,slot=SLOT,limit=MAX_CASES)
        self.assertFalse(valid_receipt({**result,"evaluated":MAX_CASES+1},SHA,MAX_CASES))
        self.assertFalse(valid_receipt({**result,"publication_authorized":True},SHA,MAX_CASES))
        self.assertFalse(valid_receipt({**result,"totals":{"PASS":1}},SHA,MAX_CASES))
