import unittest
from unittest.mock import Mock
from capacity_control import *
from capacity_gate import load
from unittest.mock import patch

SHA="a"*40
def response(ms=100, **counts):
    return {"ok":True,"contract":CONTRACT,"sha":SHA,"snapshot":{
        **dict.fromkeys(KEYS,0),**counts,"sample_limit":128,"db_ms":ms}}

class CapacityTests(unittest.TestCase):
    def test_pressure_caps_and_backlog_precedence(self):
        for p,t,pressure in [(response(),1,"GREEN"),(response(1800),2,"AMBER"),
            (response(4000),3,"HOLD"),(None,1,"HOLD"),(response(),14,"HOLD")]:
            plan=make_plan(p,SHA,101,elapsed=t,now=100)
            self.assertEqual(plan["pressure"],pressure)
            self.assertTrue(valid_capacity_plan(plan,SHA,101,now=101))
            self.assertTrue(all(0<=v<=LIMITS[k] for k,v in plan["caps"].items()))
        backlog=make_plan(response(public_candidates=20),SHA,101,elapsed=1,now=100)
        self.assertEqual(backlog["caps"]["intake"],1)
        self.assertLess(backlog["caps"]["training_steps"],LIMITS["training_steps"])
        self.assertEqual(backlog["caps"]["review"],32)
    def test_stale_future_forged_identity_and_sample(self):
        p=make_plan(response(),SHA,101,elapsed=1,now=100)
        self.assertFalse(valid_capacity_plan(p,SHA,102,now=101))
        self.assertFalse(valid_capacity_plan(p,"b"*40,101,now=101))
        self.assertFalse(valid_capacity_plan(p,SHA,101,now=99))
        self.assertFalse(valid_capacity_plan(p,SHA,101,now=100+TTL+1))
        p["caps"]["intake"]=1000000
        self.assertFalse(valid_capacity_plan(p,SHA,101,now=101))
        self.assertFalse(valid_snapshot(response(public_candidates=129),SHA))
        self.assertFalse(valid_snapshot(response(float("nan")),SHA))
    def test_read_only_bounded_and_closed(self):
        c=Mock(backend="postgres")
        a=Mock();a.fetchone.return_value={"gap_pending":1,"gap_staged":0,"gap_retest":0,"gap_failed":0}
        b=Mock();b.fetchone.return_value={"public_candidates":1,"approved_candidates":2,"held_geo":1}
        c.execute.side_effect=[None,None,None,a,b]
        p=read_snapshot(lambda:c,sha=SHA,enabled=lambda:True)
        self.assertTrue(valid_snapshot(p,SHA))
        self.assertEqual(p["snapshot"]["held_geo"],1)
        self.assertEqual(c.execute.call_count,5)
        sqls=[call.args[0] for call in c.execute.call_args_list]
        self.assertEqual(sqls[0],"SET TRANSACTION READ ONLY")
        self.assertTrue(all("LIMIT 128" in sql for sql in sqls[3:]))
        c.rollback.assert_called_once();c.close.assert_called_once()
        self.assertFalse(read_snapshot(lambda:c,sha=SHA,enabled=lambda:False)["ok"])
    def test_held_subset_is_optional_and_bounded(self):
        for n in (True, -1, 3, "2", 1.0):
            self.assertFalse(valid_snapshot(response(public_candidates=2, held_geo=n), SHA))
        self.assertEqual(intake_backlog(response(public_candidates=2)["snapshot"]), 2)
        self.assertFalse(valid_snapshot(response(extra_count=1), SHA))
    def test_consumer_requires_digest_and_exact_sha(self):
        p=make_plan(response(),SHA,101,elapsed=1)
        import json
        with patch("capacity_gate.artifacts",return_value=[{"digest":"sha256:test"}]), \
             patch("capacity_gate.trusted_artifact",return_value={"head_sha":SHA,"id":101}), \
             patch("capacity_gate.read_archive",return_value=json.dumps(p)):
            self.assertEqual(load(SHA,102),p)
            self.assertIsNone(load("b"*40,102))
        with patch("capacity_gate.artifacts",return_value=[{}]), \
             patch("capacity_gate.trusted_artifact",return_value={"head_sha":SHA,"id":101}):
            self.assertIsNone(load(SHA,102))

    def test_active_backlog_and_pressure_boundaries(self):
        for queued, expected in [(2,(24,12,6)),(7,(24,12,6)),(8,(18,10,3)),
                                 (15,(18,10,3)),(16,(12,8,1))]:
            for lane in ("gap_retest","gap_staged"):
                sample=response(public_candidates=125, held_geo=125, **{lane:queued})
                plan=make_plan(sample,SHA,101,elapsed=3.942,now=100)
                self.assertTrue(valid_capacity_plan(plan,SHA,101,now=100))
                caps=plan["caps"]
                self.assertEqual(tuple(caps[k] for k in ("training_steps","training_batch","intake")),expected)
                self.assertEqual(make_plan(sample,SHA,101,elapsed=7)["caps"],AMBER)
                self.assertEqual(make_plan(sample,SHA,101,elapsed=13)["caps"],HOLD)

    def test_legacy_and_partial_hold_still_throttle(self):
        for extra in ({},{"held_geo":109}):
            plan=make_plan(response(public_candidates=125,**extra),SHA,101,elapsed=1)
            self.assertEqual(plan["caps"]["intake"],1)
