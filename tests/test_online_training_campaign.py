from unittest import TestCase
from unittest.mock import Mock
from test_adaptive_training_engine import claim
from online_training_campaign import review, valid_receipt, make_pool, PROGRAM, TARGET
from online_adaptive_review import eligible_rows
from province_data import CURRENT_BY_CODE

SHA="a"*40
def rows():
    return [claim(i,"entity:"+str(i)) for i in range(80)]
def gap(_):
    return {"ok":True,"data_status":"UNKNOWN"}

class NationalCampaignTests(TestCase):
    def run_tick(self, **kw):
        return review(**{"sha":SHA,"expected_sha":SHA,"approved_rows":rows(),"answer":gap,
                          "enabled":lambda:True,"slot":500000,**kw})
    def test_bound_receipt_no_punctuation_or_raw_text(self):
        r=self.run_tick()
        self.assertTrue(valid_receipt(r,SHA,12))
        self.assertEqual(r["program"],PROGRAM)
        self.assertEqual(r["target"],TARGET)
        self.assertEqual(r["evaluated"],12)
        self.assertEqual(r["totals"],{"GAP":12})
        self.assertTrue(all(c["countable"] for c in r["cases"]))
        self.assertTrue(all(c["development_result"] is None for c in r["cases"] if c["split"]=="acceptance"))
        self.assertTrue(all(c["development_result"]=="GAP" for c in r["cases"] if c["split"]=="development"))
        self.assertEqual(r["pool_size"],24*r["eligible_claims"])
        self.assertEqual(set(r["province_codes_with_claims"]+r["province_codes_missing"]),set(CURRENT_BY_CODE))
        self.assertFalse(r["next_stage_authorized"])
        self.assertNotIn(rows()[0]["question"],str(r))
    def test_exact_sha_id_and_rotation(self):
        a=self.run_tick()
        b=self.run_tick(sha="b"*40,expected_sha="b"*40)
        self.assertEqual(a["cases"],b["cases"])
        c=self.run_tick(slot=500001)
        self.assertFalse(set(x["case_id"] for x in a["cases"])&set(x["case_id"] for x in c["cases"]))
    def test_stop_sha_and_excess_limit_prevent_calls(self):
        answer=Mock()
        for kwargs in ({"enabled":lambda:False},{"expected_sha":"b"*40},{"limit":1000000}):
            self.assertFalse(self.run_tick(answer=answer,**kwargs)["ok"])
        answer.assert_not_called()
    def test_stop_mid_tick_and_error_backpressure(self):
        enabled=Mock(side_effect=[True,True,False])
        self.assertFalse(self.run_tick(enabled=enabled)["ok"])
        r=self.run_tick(answer=lambda q:None)
        self.assertTrue(valid_receipt(r,SHA,12))
        self.assertEqual(r["evaluated"],1)
        self.assertEqual(r["totals"],{"ERROR":1})
        self.assertFalse(r["cases"][0]["countable"])
    def test_forged_and_duplicate_receipts_rejected(self):
        r=self.run_tick()
        for changes in ({"target":10_000_000},{"evaluated":13},{"next_stage_authorized":True},
                        {"totals":{"PASS":12}},{"cases":[r["cases"][0]]*12}):
            self.assertFalse(valid_receipt({**r,**changes},SHA,12))

    def test_exact_current_main_live_gate(self):
        from production_version_gate import verify
        replies={"/__version":{"commit":SHA},"/health?learning=1":dict.fromkeys(
            ("enabled","model_ready","national_ready","language_ready","probe"),True)}
        self.assertTrue(verify(SHA,read_url=replies.__getitem__,remote_head=lambda:SHA,require_learning=True))
        with self.assertRaises(ValueError):
            verify(SHA,read_url=replies.__getitem__,remote_head=lambda:"b"*40)
        replies["/health?learning=1"]["language_ready"]=False
        with self.assertRaises(ValueError):
            verify(SHA,read_url=replies.__getitem__,remote_head=lambda:SHA,require_learning=True)
