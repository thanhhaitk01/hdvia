"""Admission, cursor, checkpoint and exact million-boundary regression tests."""
import gzip,json,os,tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock,patch
from test_adaptive_training_engine import claim
from qa.adaptive_training import digest
from campaign_rollover import plan,step,valid_plan,valid_step
import campaign_rollover_worker as worker
SHA="a"*40
def rows():
    return [claim(i,"entity:"+str(i)) for i in range(80)]
def gap(_):
    return {"ok":True,"data_status":"UNKNOWN"}
def p(cursor=0,sha=SHA):
    return plan(sha=sha,expected_sha=sha,approved_rows=rows(),enabled=lambda:True,cursor=cursor)

class CampaignRolloverTests(TestCase):
    def test_plan_unique_and_version_independent(self):
        a=p();b=p(128);c=p(sha="b"*40)
        self.assertTrue(valid_plan(a,SHA,0))
        self.assertTrue(valid_plan(b,SHA,128))
        self.assertEqual(a["cases"],c["cases"])
        self.assertFalse(set(x["case_id"] for x in a["cases"])&set(x["case_id"] for x in b["cases"]))
        self.assertTrue(all(x["level"]==1 for x in a["cases"][:80]))
        self.assertFalse(valid_plan({**a,"next_cursor":99},SHA,0))
    def test_step_fenced_to_exact_approved_snapshot_and_ids(self):
        a=p();ids=[c["case_id"] for c in a["cases"][:4]]
        base=dict(sha=SHA,expected_sha=SHA,approved_rows=rows(),enabled=lambda:True,
                  answer=gap,snapshot=a["snapshot_sha256"],case_ids=ids)
        r=step(**base)
        self.assertTrue(valid_step(r,SHA,a["snapshot_sha256"],ids))
        self.assertEqual(r["evaluated"],4)
        answer=Mock()
        for extra in ({"case_ids":["f"*64]},{"snapshot":"f"*64},{"enabled":lambda:False},
                      {"case_ids":ids*4},{"expected_sha":"b"*40}):
            self.assertFalse(step(**{**base,**extra,"answer":answer})["ok"])
        answer.assert_not_called()
    def test_actual_million_boundary_compact_state_and_second_round(self):
        s=worker.empty_state()
        # Pure simulated compact checkpoint, not one million engine invocations.
        for i in range(41666):s["masks"][digest(["family",i])]=(1<<24)-1
        family=digest("last");s["masks"][family]=(1<<15)-1
        s["total"]=999999;worker.normalize_stage(s);worker.validate_state(s)
        c={"family":family,"bit":15,"case_id":digest("case15")}
        self.assertTrue(worker.record(s,c))
        self.assertEqual((s["stage"],s["stage_progress"],s["total"]),(2,0,1000000))
        self.assertFalse(worker.record(s,c))
        self.assertTrue(worker.record(s,{"family":family,"bit":16,"case_id":digest("case16")}))
        self.assertEqual((s["stage"],s["stage_progress"],s["total"]),(2,1,1000001))
        restored=json.loads(gzip.decompress(gzip.compress(json.dumps(s).encode())))
        worker.validate_state(restored)
        self.assertFalse(worker.record(restored,c))
    def test_legacy_receipt_dedup_and_quality_gate(self):
        s=worker.empty_state()
        a=p();c=a["cases"][0];s["legacy"]=[c["case_id"]];s["total"]=1;worker.normalize_stage(s)
        self.assertFalse(worker.record(s,c))
        self.assertEqual(s["legacy"],[]);self.assertEqual(s["total"],1)
        worker.validate_state(s)
        for split in ("development","acceptance"):
            q=worker.qgroup(s,{"level":2,"split":split})
            q["families"]={digest([split,i]):True for i in range(30)};q["pass"]=20
        self.assertFalse(worker.promote(s))
        for q in s["quality"]["2"].values():q["pass"]=30
        self.assertTrue(worker.promote(s));self.assertEqual(s["level_cap"],3)
        self.assertFalse(worker.promote(s))
    def test_checkpoint_fail_closed_on_missing_prior_worker(self):
        with patch.object(worker,"artifacts",return_value=[]),patch.object(worker,"gh",side_effect=[
            {"workflow_runs":[{"id":worker.ANCHOR_RUN+1,"head_sha":"b"*40}]},
            {"jobs":[{"name":"campaign","steps":[{"name":"Run resumable adaptive campaign worker",
                       "status":"completed","conclusion":"success"}]}]}]):
            with self.assertRaises(ValueError):worker.restore(worker.ANCHOR_RUN+2)
    def test_worker_runs_multiple_microbatches_resumes_and_never_counts_twice(self):
        s=worker.empty_state();rlist=rows()
        def remote(url,credential,path,body,**kwargs):
            if body["mode"]=="capacity_snapshot":
                from capacity_control import CONTRACT, KEYS
                r={"ok":True,"contract":CONTRACT,"sha":SHA,
                   "snapshot":{**dict.fromkeys(KEYS,0),"db_ms":30,"sample_limit":128}}
            elif body["mode"]=="campaign_plan":
                r=plan(sha=SHA,expected_sha=SHA,approved_rows=rlist,enabled=lambda:True,
                       cursor=body["cursor"],limit=body["limit"])
            else:
                r=step(sha=SHA,expected_sha=SHA,approved_rows=rlist,enabled=lambda:True,
                       answer=gap,snapshot=body["snapshot"],case_ids=body["case_ids"])
            assert kwargs["validate"](r)
            return {"ok":True,"response":r}
        def restore(_):return s
        with tempfile.TemporaryDirectory() as d, patch.object(worker,"STATE_PATH",Path(d)/"state.json.gz"),\
             patch.object(worker,"RECEIPTS_PATH",Path(d)/"receipts.json"),\
             patch.object(worker,"CAPACITY_PATH",Path(d)/"capacity.json"),patch.object(worker,"restore",side_effect=restore),\
             patch.object(worker,"verify",return_value=True),patch.object(worker,"token",return_value="test"),\
             patch.object(worker,"call_json",side_effect=remote),patch.object(worker,"MAX_STEPS",2),\
             patch.object(worker.time,"sleep"),patch.dict(os.environ,{"GITHUB_SHA":SHA,"GITHUB_RUN_ID":str(worker.ANCHOR_RUN+2),
                 "GITHUB_REF":"refs/heads/main","GITHUB_REPOSITORY":worker.REPO}):
            worker.main()
            first=s["total"];cursor=s["cursor"]
            self.assertEqual(first,10)
            self.assertGreater(cursor,0)
            self.assertEqual(s["batch"],8)
            os.environ["GITHUB_RUN_ID"]=str(worker.ANCHOR_RUN+3)
            worker.main()
            self.assertEqual(s["total"],28)
            self.assertGreater(s["cursor"],cursor)
            self.assertEqual(s["level_cap"],2)
            worker.validate_state(json.loads(gzip.decompress(worker.STATE_PATH.read_bytes())))
