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

class CampaignRoundTests(TestCase):
    def test_full_round_required_before_promotion(self):
        s=worker.empty_state()
        for level in (1,2):
            for split in ("development","acceptance"):
                q=worker.qgroup(s,dict(level=level,split=split))
                q.update(families={digest([split,i]):True for i in range(30)},**{"pass":30})
        s["cursor"]=120
        # Excellent prefix, but two eligible families still untested.
        self.assertFalse(worker.promote_complete(s,62))
        self.assertEqual(s["level_cap"],2)
        s["cursor"]=124
        with self.assertRaises(ValueError):
            worker.promote_complete(s,62)
        s["cursor"]=120
        self.assertTrue(worker.promote_complete(s,60))
        self.assertEqual(s["level_cap"],3)
        self.assertFalse(worker.promote_complete(s,60))

    def test_complete_round_restarts_without_spending_distinct_credit(self):
        a=p()
        s=dict(worker.empty_state(),scope_sha=SHA,snapshot=a["snapshot_sha256"],
               cursor=160,status="HOLD_QUALITY_GATE_OR_NEW_EVIDENCE")
        for page in [a,p(128)]:
            for c in page["cases"]:
                if c["level"]<=2:
                    worker.record(s,c)
                    worker.qgroup(s,c)["families"][c["family"]]=True
        old_masks=dict(s["masks"])
        completed_quality=json.dumps(s["quality"])
        for i in range(1,105):
            worker.resume_round(s,a)
            self.assertEqual(s["calibration_round"],i+1)
            self.assertEqual((s["cursor"],s["level_cap"],s["quality"]),(0,2,{}))
            self.assertEqual(s["masks"],old_masks)
            self.assertFalse(worker.record(s,a["cases"][0]))
            self.assertEqual((s["total"],s["stage"],s["stage_progress"]),(160,1,160))
            s["cursor"]=160
            s["quality"]=json.loads(completed_quality)
        s["cursor"]=44
        worker.resume_round(s,a)
        self.assertEqual((s["cursor"],s["calibration_round"]),(44,105))
        worker.resume_round(s,dict(a,snapshot_sha256="b"*64))
        self.assertEqual((s["cursor"],s["level_cap"],s["calibration_round"]),(0,2,1))
        self.assertEqual(s["masks"],old_masks)

    def test_largest_level_and_invalid_boundaries(self):
        a=p()
        s=dict(worker.empty_state(),scope_sha=SHA,snapshot=a["snapshot_sha256"],
               cursor=a["pool_size"],level_cap=4,calibration_round=18)
        for level in range(1,5):
            for c in a["cases"][:80]:
                worker.qgroup(s,dict(c,level=level))["families"][c["family"]]=True
        worker.resume_round(s,a)
        self.assertEqual((s["cursor"],s["level_cap"],s["calibration_round"]),(0,4,19))
        with self.assertRaises(ValueError):
            worker.resume_round(dict(s,cursor=a["pool_size"]+1),a)
        with self.assertRaises(ValueError):
            worker.resume_round(s,dict(a,pool_size=1))
        for n in (True,0,-1,2.5):
            with self.assertRaises(ValueError):
                worker.validate_state(dict(s,calibration_round=n))

    def test_replay_uses_real_plan_keeps_split_and_respects_wait(self):
        # Use actual plan, step and receipt validation with a tiny synthetic ledger.
        from capacity_control import CONTRACT, KEYS
        from event_relay import decide
        data=rows()[:3]
        s=worker.empty_state()
        calls=[]
        def remote(url,credential,path,body,**kwargs):
            if body["mode"]=="capacity_snapshot":
                r=dict(ok=True,contract=CONTRACT,sha=SHA,
                       snapshot={**dict.fromkeys(KEYS,0),"db_ms":20,"sample_limit":128})
            elif body["mode"]=="campaign_plan":
                r=plan(sha=SHA,expected_sha=SHA,approved_rows=data,enabled=lambda:True,
                       cursor=body["cursor"],limit=body["limit"])
            else:
                calls.extend(body["case_ids"])
                r=step(sha=SHA,expected_sha=SHA,approved_rows=data,enabled=lambda:True,
                       answer=gap,snapshot=body["snapshot"],case_ids=body["case_ids"])
            self.assertTrue(kwargs["validate"](r))
            return {"ok":True,"response":r}
        with tempfile.TemporaryDirectory() as d, patch.object(worker,"STATE_PATH",Path(d)/"state.gz"), \
             patch.object(worker,"RECEIPTS_PATH",Path(d)/"receipts.json"), \
             patch.object(worker,"CAPACITY_PATH",Path(d)/"capacity.json"),patch.object(worker,"restore",return_value=s), \
             patch.object(worker,"verify",return_value=True),patch.object(worker,"token",return_value="test"), \
             patch.object(worker,"call_json",side_effect=remote),patch.object(worker.time,"sleep"), \
             patch.dict(os.environ,{"GITHUB_SHA":SHA,"GITHUB_REF":"refs/heads/main","GITHUB_REPOSITORY":worker.REPO}):
            for i in range(3):
                if i==2:
                    s["hold_until"]=0
                run=worker.ANCHOR_RUN+i+1
                os.environ["GITHUB_RUN_ID"]=str(run)
                worker.main()
                envs=json.loads(worker.RECEIPTS_PATH.read_bytes())
                handoff=decide(s,json.loads(worker.CAPACITY_PATH.read_bytes()),envs,SHA,run)
                self.assertEqual(handoff["evaluated"],0 if i==1 else 6)
                self.assertEqual(handoff["new_countable"],6 if i==0 else 0)
                self.assertEqual(s["level_cap"],2)
                self.assertEqual(s["stage_progress"],6)
                self.assertEqual(s["calibration_round"],1 if i<2 else 2)
                self.assertEqual(sum(len(g["families"]) for g in s["quality"]["2"].values()),3)
                self.assertNotIn("training",handoff["actions"])
                worker.validate_state(json.loads(gzip.decompress(worker.STATE_PATH.read_bytes())))
            self.assertEqual(len(calls),12)
            self.assertEqual(calls[:6],calls[6:])
            self.assertEqual(len(set(calls)),6)

    def test_replay_does_not_pool_votes_or_previous_development_failures(self):
        a=p()
        s=dict(worker.empty_state(),scope_sha=SHA,snapshot=a["snapshot_sha256"],
               cursor=160,calibration_round=7)
        c=next(item for item in a["cases"] if item["split"]=="development")
        r=step(sha=SHA,expected_sha=SHA,approved_rows=rows(),enabled=lambda:True,answer=gap,
               snapshot=s["snapshot"],case_ids=[c["case_id"]])
        s["development_review"]=worker.prepare_review(s,[c],r)
        worker.record(s,c)
        for page in [a,p(128)]:
            for item in page["cases"]:
                if item["level"]<=2:
                    worker.qgroup(s,item)["families"][item["family"]]=True
        worker.validate_state(s)
        worker.resume_round(s,a)
        self.assertNotIn("development_review",s)
        self.assertTrue(worker.quality_needed(s,c))
        self.assertTrue(worker.seen(s,c))
        self.assertEqual(s["calibration_round"],8)
        self.assertEqual(s["batch"],4)
        worker.validate_state(s)

    def test_mixing_split_membership_or_using_extra_votes_cannot_promote(self):
        s=worker.empty_state()
        for level in (1,2):
            for split in ("development","acceptance"):
                q=worker.qgroup(s,dict(level=level,split=split))
                q["families"]={digest([split,i]):True for i in range(30)}
                q["pass"]=30
        s["cursor"]=120
        dev=s["quality"]["2"]["development"]["families"]
        del dev[digest(["development",0])]
        dev[digest(["acceptance",0])]=True
        with self.assertRaises(ValueError):
            worker.promote_complete(s,60)
        self.assertEqual(s["level_cap"],2)

    def test_incomplete_checkpoint_cannot_silently_restart(self):
        a=p()
        s=dict(worker.empty_state(),scope_sha=SHA,snapshot=a["snapshot_sha256"],
               cursor=160,calibration_round=7,status="HOLD_RECONCILE_REMOTE_OR_VERSION")
        with self.assertRaises(ValueError):
            worker.resume_round(s,a)
        self.assertEqual((s["cursor"],s["calibration_round"]),(160,7))

    def test_last_slow_step_does_not_shorten_round_cooldown(self):
        from capacity_control import CONTRACT, KEYS
        data=rows()[:3]
        s=worker.empty_state()
        clock=Mock()
        clock.time.return_value=5000
        clock.monotonic.return_value=0
        seen=[]
        def remote(url,credential,path,body,**kwargs):
            if body["mode"]=="capacity_snapshot":
                r=dict(ok=True,contract=CONTRACT,sha=SHA,
                       snapshot={**dict.fromkeys(KEYS,0),"db_ms":20,"sample_limit":128})
            elif body["mode"]=="campaign_plan":
                r=plan(sha=SHA,expected_sha=SHA,approved_rows=data,enabled=lambda:True,
                       cursor=body["cursor"],limit=body["limit"])
            else:
                seen.extend(body["case_ids"])
                if len(seen)==6:
                    clock.monotonic.return_value=13
                r=step(sha=SHA,expected_sha=SHA,approved_rows=data,enabled=lambda:True,
                       answer=gap,snapshot=body["snapshot"],case_ids=body["case_ids"])
            self.assertTrue(kwargs["validate"](r))
            return {"ok":True,"response":r}
        with tempfile.TemporaryDirectory() as d, patch.object(worker,"STATE_PATH",Path(d)/"state.gz"), \
             patch.object(worker,"RECEIPTS_PATH",Path(d)/"receipts.json"), \
             patch.object(worker,"CAPACITY_PATH",Path(d)/"capacity.json"),patch.object(worker,"restore",return_value=s), \
             patch.object(worker,"verify",return_value=True),patch.object(worker,"token",return_value="test"), \
             patch.object(worker,"call_json",side_effect=remote),patch.object(worker,"time",clock), \
             patch.dict(os.environ,{"GITHUB_SHA":SHA,"GITHUB_REF":"refs/heads/main","GITHUB_REPOSITORY":worker.REPO}):
            for i,at in enumerate((5000,6801,8599,8600)):
                clock.time.return_value=at
                os.environ["GITHUB_RUN_ID"]=str(worker.ANCHOR_RUN+i+1)
                worker.main()
                if i<3:
                    self.assertEqual(s["status"],"HOLD_BACKPRESSURE")
                    self.assertEqual(s["hold_until"],8600)
                    self.assertEqual((len(seen),s["calibration_round"]),(6,1))
                else:
                    self.assertEqual((len(seen),s["calibration_round"]),(12,2))
                    self.assertEqual(s["stage_progress"],6)


class PairedDevelopmentRecheckTests(TestCase):
    def observe(self, s, plan, data, cases, outcomes, *, legacy=False):
        ids = [c["case_id"] for c in cases]
        sha = plan["sha"]
        with patch("campaign_rollover.grade", side_effect=outcomes):
            r = step(sha=sha, expected_sha=sha, approved_rows=data, enabled=lambda:True,
                     answer=gap,snapshot=plan["snapshot_sha256"],case_ids=ids)
        self.assertTrue(valid_step(r,sha,plan["snapshot_sha256"],ids))
        review = worker.prepare_review(s,cases,r)
        comparison = {} if legacy else worker.prepare_recheck(s,cases,r)
        for c, case in zip(cases, r["cases"]):
            if case["countable"]:
                worker.record(s,c)
        s.update(development_review=review,**comparison)
        worker.validate_state(s)

    def test_legacy_failures_after_sha_and_snapshot_change_use_only_matching_development(self):
        a=p()
        s=worker.empty_state()
        worker.resume_round(s,a)
        dev=[c for c in a["cases"] if c["split"]=="development" and c["bit"]==0][:4]
        blind=next(c for c in a["cases"] if c["split"]=="acceptance")
        self.observe(s,a,rows(),[*dev,blind],["GAP","UNMATCHED_VERIFIED","PARTIAL","PASS","GAP"],legacy=True)
        newer=rows()+[claim(91,"entity:91")]
        sha="b"*40
        b=plan(sha=sha,expected_sha=sha,approved_rows=newer,enabled=lambda:True,cursor=0)
        worker.resume_round(s,b)
        self.assertNotIn("development_review",s)
        self.assertEqual(worker.recheck_summary(s)["targets"],3)
        self.assertNotIn(blind["case_id"],json.dumps(s["development_recheck"]))
        self.observe(s,b,newer,[dev[0],dev[1],blind],["PASS","GAP","PASS"])
        s=worker.validate_state(json.loads(gzip.decompress(gzip.compress(json.dumps(s).encode()))))
        worker.resume_round(s,b)
        self.observe(s,b,newer,[dev[2]],["ERROR"])
        report=worker.recheck_summary(s)
        self.assertEqual(report["transitions"],{"GAP->PASS":1,"UNMATCHED_VERIFIED->GAP":1})
        self.assertEqual((report["paired"],report["unpaired"],report["recovered"],report["controls"]),(2,1,1,0))
        self.assertEqual((report["from_sha"],report["to_sha"]),(SHA,sha))
        self.assertNotEqual(report["from_snapshot"],report["to_snapshot"])
        self.assertEqual((s["total"],s["level_cap"],s["quality"]),(5,2,{}))
        self.assertNotIn(dev[0]["case_id"],json.dumps(report))

    def test_controls_regressions_revision_exclusion_and_tamper_checks(self):
        from copy import deepcopy
        a=p()
        s=worker.empty_state()
        worker.resume_round(s,a)
        dev=[c for c in a["cases"] if c["split"]=="development" and c["bit"]==0][:3]
        self.observe(s,a,rows(),dev,["PASS","PASS","GAP"])
        newer=rows()
        from campaign_rollover import catalogue
        claim_id=next(case.claim_id for case in catalogue(newer,SHA)[2] if case.case_id==dev[2]["case_id"])
        row=next(r for r in newer if r["knowledge_id"]==claim_id)
        row["revision"]=2
        row["provenance"][0]["revision"]=2
        b=plan(sha=SHA,expected_sha=SHA,approved_rows=newer,enabled=lambda:True,cursor=0)
        revised=next(c for c in b["cases"] if c["bit"]==0 and c not in a["cases"])
        worker.resume_round(s,b)
        self.observe(s,b,newer,[*dev[:2],revised],["PARTIAL","PASS","PASS"])
        report=worker.recheck_summary(s)
        self.assertEqual((report["controls"],report["recovered"],report["regressed"],report["unpaired"]),(2,0,1,1))
        self.assertNotIn(revised["case_id"],s["development_recheck"]["observed"])
        for changes in ({"from_sha":"wrong"},{"observed":{"bad":"PASS"}},{"observed":{dev[0]["case_id"]:"ERROR"}},
                        {"targets":{dev[0]["case_id"]:["f"*64,0,"UNMAPPED","GAP"]}}):
            altered=deepcopy(s)
            altered["development_recheck"].update(changes)
            with self.assertRaises(ValueError):
                worker.validate_state(altered)

    def test_probe_does_not_increase_live_budget_or_receipt_votes(self):
        from capacity_control import CONTRACT, KEYS
        s=worker.empty_state()
        calls=[]
        def remote(url,credential,path,body,**kwargs):
            if body["mode"]=="capacity_snapshot":
                r=dict(ok=True,contract=CONTRACT,sha=SHA,
                       snapshot={**dict.fromkeys(KEYS,0),"db_ms":20,"sample_limit":128})
            elif body["mode"]=="campaign_plan":
                r=p()
            else:
                calls.append((len(body["case_ids"]),body.get("fixed_probe",False)))
                r=step(sha=SHA,expected_sha=SHA,approved_rows=rows(),enabled=lambda:True,
                       answer=gap,snapshot=body["snapshot"],case_ids=body["case_ids"],
                       fixed_probe=body.get("fixed_probe",False))
            self.assertTrue(kwargs["validate"](r))
            return {"ok":True,"response":r}
        with tempfile.TemporaryDirectory() as d, patch.object(worker,"STATE_PATH",Path(d)/"state.gz"), \
             patch.object(worker,"RECEIPTS_PATH",Path(d)/"receipts.json"), \
             patch.object(worker,"CAPACITY_PATH",Path(d)/"capacity.json"),patch.object(worker,"restore",return_value=s), \
             patch.object(worker,"verify",return_value=True),patch.object(worker,"token",return_value="test"), \
             patch.object(worker,"call_json",side_effect=remote),patch.object(worker.time,"sleep"), \
             patch.object(worker,"MAX_STEPS",3),patch.dict(os.environ,{"GITHUB_SHA":SHA,"GITHUB_REF":"refs/heads/main",
                 "GITHUB_REPOSITORY":worker.REPO,"GITHUB_RUN_ID":str(worker.ANCHOR_RUN+1)}):
            worker.main()
            self.assertEqual(calls,[(4,False),(6,False),(7,True)])
            envelopes=json.loads(worker.RECEIPTS_PATH.read_bytes())
            self.assertTrue(all("fixed_qa" not in env["receipt"] for env in envelopes))
            self.assertEqual((s["cursor"],s["total"]),(17,17))
            self.assertEqual(sum(len(g["families"]) for g in s["quality"]["1"].values()),17)
