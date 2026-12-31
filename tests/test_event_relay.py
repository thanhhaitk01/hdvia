import copy
import datetime as dt
import unittest
from unittest.mock import Mock, patch
from test_campaign_rollover import p, rows, gap, SHA
from campaign_rollover import step
from campaign_rollover_worker import empty_state, record
from capacity_control import make_plan, CONTRACT, KEYS
from event_relay import decide, admission, dispatch, WORKFLOW, INTAKE, MAX_INTAKE_STARTS_PER_UTC_DAY

RUN = 123456789
NOW = 10000

def sample(**extra):
    return {"ok": True, "contract": CONTRACT, "sha": SHA,
            "snapshot": {**dict.fromkeys(KEYS, 0), "sample_limit": 128, "db_ms": 20, **extra}}

def fixture(**extra):
    a = p()
    cases = a["cases"][:4]
    r = step(sha=SHA, expected_sha=SHA, approved_rows=rows(), enabled=lambda:True,
             answer=gap, snapshot=a["snapshot_sha256"], case_ids=[c["case_id"] for c in cases])
    s = empty_state()
    for c in cases:
        record(s, c)
    s.update(scope_sha=SHA, snapshot=a["snapshot_sha256"], cursor=4,
             last_run=RUN, status="RESUME_NEXT_WATCHDOG", hold_until=NOW)
    q = make_plan(sample(**extra), SHA, RUN, elapsed=1, now=NOW)
    return s, q, [{"ok": True, "status": "SUCCESS", "http_status": 200,
                   "receipt": {k:v for k,v in r.items() if k!="ok"}, "new_countable": 4}]

class RelayTests(unittest.TestCase):
    def test_manual_hold_does_not_starve_intake_or_exceed_limits(self):
        s, q, r = fixture(gap_pending=16, gap_staged=2, public_candidates=127, held_geo=125)
        s["status"]="HOLD_QUALITY_GATE_OR_NEW_EVIDENCE"
        d = decide(s,q,r,SHA,RUN,now=NOW)
        self.assertEqual(d["intake_backlog"], 4)
        self.assertEqual(d["actions"]["intake"]["cap"], 6)
        self.assertEqual(set(d["actions"]), {"curator_review", "intake"})
        self.assertFalse(d["publication_authorized"])
        self.assertEqual(d["development_review"]["priorities"], [])
        for changes in (dict(held_geo=113),dict(gap_retest=16),dict(db_ms=1800)):
            s,q,r=fixture(**{**dict(gap_pending=16,gap_staged=2,public_candidates=127,held_geo=125),**changes})
            self.assertNotIn("intake",decide(s,q,r,SHA,RUN,now=NOW)["actions"])
    def test_progress_routes_intake_and_training(self):
        s, q, r = fixture(gap_pending=2)
        d = decide(s, q, r, SHA, RUN, now=NOW)
        self.assertEqual(d["evaluated"], 4)
        self.assertEqual(set(d["actions"]), {"training", "intake"})
        self.assertFalse(d["publication_authorized"])
    def test_backlog_routes_authorized_review_without_intake(self):
        s, q, r = fixture(gap_pending=7, gap_retest=1, gap_failed=1, public_candidates=127)
        d = decide(s, q, r, SHA, RUN, now=NOW)
        self.assertEqual(set(d["actions"]), {"training", "curator_review", "recheck", "field"})
        self.assertEqual(d["actions"]["training"]["cap"], 12)
        self.assertEqual(d["actions"]["curator_review"]["status"], "READY_FOR_AUTHORIZED_REVIEW")
    def test_no_progress_quality_hold_or_capacity_hold_does_not_chain(self):
        s, q, r = fixture()
        self.assertNotIn("training", decide(s, q, [], SHA, RUN, now=NOW)["actions"])
        s["status"]="HOLD_QUALITY_GATE_OR_NEW_EVIDENCE"
        self.assertNotIn("training", decide(s, q, r, SHA, RUN, now=NOW)["actions"])
        q=make_plan(None,SHA,RUN,elapsed=1,now=NOW)
        self.assertEqual(decide(s,q,r,SHA,RUN,now=NOW)["actions"],{})
    def test_stale_and_tampered_receipts_fail_closed(self):
        s, q, r = fixture()
        for state, plan, receipts, when in (
            (s,q,r,NOW+6000), ({**s,"last_run":RUN-1},q,r,NOW), (s,q,r*2,NOW),
            (s,q,[{**r[0],"new_countable":5}],NOW),
        ):
            with self.assertRaises(ValueError):
                decide(state,plan,receipts,SHA,RUN,now=when)
        corrupted=copy.deepcopy(r)
        corrupted[0]["receipt"]["sha"]="b"*40
        with self.assertRaises(ValueError):
            decide(s,q,corrupted,SHA,RUN,now=NOW)
    def test_daily_cap_and_other_active_run(self):
        read=Mock(return_value={"total_count":96,"workflow_runs":[]})
        self.assertEqual(admission(WORKFLOW,RUN,96,read=read),"DAILY_LIMIT_OR_UNKNOWN")
        read=Mock(side_effect=[{"total_count":1,"workflow_runs":[]},{"workflow_runs":[
            {"id":RUN,"status":"in_progress"},{"id":RUN+1,"status":"queued"}]}])
        self.assertEqual(admission(WORKFLOW,RUN,96,read=read),"OTHER_RUN_ACTIVE")
        read=Mock(side_effect=[{"total_count":1,"workflow_runs":[]},{"workflow_runs":[
            {"id":RUN,"status":"in_progress"}]}])
        self.assertEqual(admission(WORKFLOW,RUN,96,read=read),"READY")
    def test_intake_four_daily_starts_and_cooldown(self):
        now = dt.datetime(2026, 12, 31, 3, 30, tzinfo=dt.timezone.utc)
        def check(total, rows):
            read = Mock(side_effect=[{"total_count": total, "workflow_runs": []},
                                     {"workflow_runs": rows}])
            return admission(INTAKE, RUN, MAX_INTAKE_STARTS_PER_UTC_DAY, now=now, read=read)
        self.assertEqual(MAX_INTAKE_STARTS_PER_UTC_DAY, 4)
        self.assertEqual(check(4, []), "DAILY_LIMIT_OR_UNKNOWN")
        self.assertEqual(check(0, []), "READY")
        self.assertEqual(check(1, [{"id": 4, "status": "completed", "created_at": "2026-12-31T00:30:00Z"}]), "READY")
        self.assertEqual(check(1, [{"id": 4, "status": "completed", "created_at": "2026-12-31T00:30:01Z"}]), "INTAKE_COOLDOWN")
        self.assertEqual(check(0, [{"id": 4, "status": "in_progress", "created_at": "2026-12-30T23:30:00Z"}]), "OTHER_RUN_ACTIVE")
        self.assertEqual(check(1, []), "HOLD_ADMISSION_HISTORY")
        self.assertEqual(check(0, [{"id": 4, "status": "completed"}]), "HOLD_ADMISSION_HISTORY")
        self.assertEqual(check(0, [{"id": 4, "status": "completed", "created_at": "2026-12-31T04:00:00Z"}]), "HOLD_ADMISSION_HISTORY")

    def test_intake_cooldown_crosses_utc_midnight(self):
        now = dt.datetime(2026, 12, 31, 0, 15, tzinfo=dt.timezone.utc)
        read = Mock(side_effect=[{"total_count": 0, "workflow_runs": []},
            {"workflow_runs": [{"id": 4, "status": "completed", "created_at": "2026-12-30T23:00:00Z"}]}])
        self.assertEqual(admission(INTAKE, RUN, MAX_INTAKE_STARTS_PER_UTC_DAY, now=now, read=read), "INTAKE_COOLDOWN")

    def test_dispatch_exact_whitelist_no_retry(self):
        with patch("event_relay.verify"),patch("event_relay.subprocess.run",side_effect=TimeoutError) as command:
            with self.assertRaises(ValueError):
                dispatch("unrelated.yml",{"expected_sha":SHA},SHA)
            with self.assertRaises(ValueError):
                dispatch(INTAKE,{"expected_sha":"b"*40},SHA)
            command.assert_not_called()
            with self.assertRaises(TimeoutError):
                dispatch(WORKFLOW,{"expected_sha":SHA,"lane":"campaign","parent_run":str(RUN)},SHA)
            command.assert_called_once()
