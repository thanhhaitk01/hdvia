from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace

import pytest
from unittest.mock import patch
from hdvia_automation_control import Ledger, task_inputs, execute, validate_result, LEASE_SECONDS

@pytest.fixture(autouse=True)
def control_stop_model():
    from selfqa_feedback_loop import offline

    settings = {"HDVIA_AUTOMATION_STOP": "0"}
    with offline(), patch("hdvia_automation_control.os", SimpleNamespace(getenv=settings.get)):
        yield


def inputs(n=4):
    q={"mode":"PLANNING_ONLY","formal_acceptance":"LOCKED","published_facts":0,"verified_facts":0,"production_write":False,"queued":n,"total":n,"remaining":0,"tasks":[]}
    t={"mode":"SOURCE_CONTENT_TRIAGE_ONLY","formal_acceptance":"LOCKED","verified_facts":0,"publication_authorized":False,"original_claim_review_required":True,"planned_cells":n,"rows":[]}
    for i in range(n):
        base={"cell_id":f"adm:01:topic:{i+1:02}","task_id":f"research{i}","province":"Hà Nội","topic":f"T{i}"}
        q["tasks"].append({**base,"publication_authorized":False,"authoritative_source_review_required":True,"external_ai_calls":0,"state":"PENDING_FACT_AND_SCOPE_REVIEW","score":.9-i*.1})
        t["rows"].append({**base,"verified":False,"publication_authorized":False,"original_claim_supplied":False,"state":"INTRO_RELEVANCE_REVIEWED","matched_intro_pages":[1],"official_reference_leads":["https://example.gov.vn"]})
    return q,t

class ControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.path=Path(self.tmp.name)/"checkpoint.sqlite"
        self.ledger=Ledger(self.path)
        self.q,self.t=inputs()
        self.rows=task_inputs(self.q,self.t)
        self.ledger.seed(self.rows)
    def tearDown(self):
        self.ledger.close()
        self.tmp.cleanup()
    def test_empty_genesis_is_idle_and_first_intake_still_allowed(self):
        with TemporaryDirectory() as tmp:
            l=Ledger(Path(tmp)/"empty.sqlite")
            try:
                self.assertEqual(task_inputs(*inputs(0),feedback=True),[])
                l.seed([])
                self.assertEqual(l.cycle()["starts"],0)
                self.assertEqual(l.parallel_cycle()["starts"],0)
                self.assertIsNone(l.db.execute("SELECT value FROM control WHERE key='input_fingerprint'").fetchone())
                l.seed(task_inputs(*inputs(1),feedback=True))
                self.assertEqual(l.parallel_cycle()["after"]["feedback_plans"],1)
                with self.assertRaises(ValueError): l.seed([])
            finally:
                l.close()

    def test_terminal_failure_blocks_entire_dependency_chain(self):
        with TemporaryDirectory() as tmp:
            l=Ledger(Path(tmp)/"failure.sqlite")
            try:
                l.seed(task_inputs(*inputs(1),feedback=True))
                for i in range(3):
                    claim=l.claim(100+i)
                    l.fail(claim,100+i)
                self.assertIsNone(l.claim(105))
                self.assertEqual(l.stats()["states"],{"BLOCKED":2,"FAILED":1})
            finally:
                l.close()

    def test_resume_and_idempotency(self):
        first=self.ledger.cycle(max_starts=3)
        self.assertEqual(first["starts"],3)
        self.ledger.close()
        self.ledger=Ledger(self.path)
        self.ledger.seed(self.rows)
        second=self.ledger.cycle(max_starts=8)
        self.assertEqual(second["starts"],5)
        self.assertEqual(second["after"]["review_plans"],4)
        self.assertEqual(self.ledger.cycle()["starts"],0)
        self.assertEqual(self.ledger.stats()["claims"],8)
    def test_dependencies_and_priority(self):
        a=self.ledger.claim(100)
        self.assertEqual(a["stage"],"SOURCE_TRIAGE")
        self.assertEqual(a["payload"]["research_task_id"],"research0")
        self.ledger.finish(a,execute(a["stage"],a["payload"]),101)
        b=self.ledger.claim(102)
        self.assertEqual(b["stage"],"REVIEW_PLAN")
        self.assertEqual(b["payload"]["research_task_id"],"research0")
        self.assertIsNotNone(b["parent"])
    def test_expired_lease_and_no_stale_finish(self):
        a=self.ledger.claim(100)
        b=self.ledger.claim(100+LEASE_SECONDS+1)
        self.assertEqual(a["id"],b["id"])
        self.assertNotEqual(a["token"],b["token"])
        with self.assertRaises(ValueError):
            self.ledger.finish(a,execute(a["stage"],a["payload"]),100+LEASE_SECONDS+2)
        self.ledger.finish(b,execute(b["stage"],b["payload"]),100+LEASE_SECONDS+2)
    def test_failure_bounded_and_dependency_blocked(self):
        for i in range(3):
            a=self.ledger.claim(100+i)
            self.ledger.fail(a,100+i)
        self.ledger.cycle()
        self.assertEqual(self.ledger.stats()["states"],{"BLOCKED":1,"DONE":6,"FAILED":1})
    def test_stop_and_pause(self):
        with patch("hdvia_automation_control.os", SimpleNamespace(getenv={"HDVIA_AUTOMATION_STOP": "1"}.get)):
            self.assertEqual(self.ledger.cycle()["starts"],0)
        a=self.ledger.claim(100)
        self.ledger.pause()
        self.assertFalse(self.ledger.finish(a,execute(a["stage"],a["payload"]),101))
        self.assertEqual(self.ledger.cycle()["starts"],0)
        self.ledger.pause(False)
        self.assertEqual(self.ledger.cycle()["after"]["review_plans"],4)
    def test_unsafe_output(self):
        a=self.ledger.claim(100)
        result=execute(a["stage"],a["payload"])
        result["publication_authorized"]=True
        with self.assertRaises(ValueError):
            self.ledger.finish(a,result,101)
        self.assertEqual(self.ledger.stats()["checkpointed"],0)
        with self.assertRaises(ValueError):validate_result("SHELL_COMMAND",result)
    def test_artifact_scope_and_changed_input(self):
        self.t["rows"][0]["official_reference_leads"]=["https://different.gov.vn"]
        with self.assertRaises(ValueError): self.ledger.seed(task_inputs(self.q,self.t))
        self.t["rows"][0]["province"]="Other"
        with self.assertRaises(ValueError):task_inputs(self.q,self.t)
    def test_budget(self):
        for n in (0,-1,1501,True):
            with self.assertRaises(ValueError):self.ledger.cycle(max_starts=n)
        self.assertEqual(self.ledger.cycle(max_starts=1)["starts"],1)
    def test_no_permission_escalation(self):
        q,t=inputs()
        for key,value in (("verified",True),("publication_authorized",True),("original_claim_supplied",True)):
            original=t["rows"][0][key]
            t["rows"][0][key]=value
            with self.assertRaises(ValueError):task_inputs(q,t)
            t["rows"][0][key]=original


    def test_security_hold_blocks_new_and_inflight_tasks_after_restart(self):
        claim=self.ledger.claim(100)
        signal={"signal_id":"test-1","monitor_id":"fixture","component":"WORKER",
                "kind":"INTEGRITY_ALERT","observed_at":101}
        receipt=self.ledger.apply_security_signals([signal],now=101)
        self.assertTrue(receipt["local_checkpoint_committed"])
        self.assertTrue(receipt["hold_automation"])
        self.assertFalse(receipt["alert_delivery_verified"])
        self.assertEqual(len(receipt["alert_requests"]),1)
        self.assertIsNone(self.ledger.claim(102))
        self.assertFalse(self.ledger.finish(claim,execute(claim["stage"],claim["payload"]),103))
        self.assertEqual(self.ledger.stats()["checkpointed"],0)
        self.ledger.close()
        self.ledger=Ledger(self.path)
        self.assertEqual(self.ledger.cycle()["starts"],0)
        with self.assertRaises(ValueError): self.ledger.pause(False)
        signal.update(signal_id="test-2",kind="HEALTH_RECOVERED",observed_at=2000)
        later=self.ledger.apply_security_signals([signal],now=2000)
        self.assertTrue(later["hold_automation"])
        self.assertEqual(later["alert_requests"],[])
        self.assertEqual(self.ledger.db.execute("SELECT count(*) FROM security_alert_outbox").fetchone()[0],1)
        self.assertEqual(self.ledger.parallel_cycle()["starts"],0)

    def test_security_hold_and_outbox_transaction_rolls_back_on_failure(self):
        signal={"signal_id":"test-1","monitor_id":"fixture","component":"WORKER",
                "kind":"INTEGRITY_ALERT","observed_at":101}
        # Fault injection in the local test database, never a live database.
        self.ledger.db.execute("CREATE TRIGGER test_alert_failure BEFORE INSERT ON security_alert_outbox BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.apply_security_signals([signal],now=101)
        self.assertEqual(self.ledger._security_state()["latched_components"],[])
        self.assertEqual(self.ledger.db.execute("SELECT count(*) FROM security_alert_outbox").fetchone()[0],0)
        self.assertIsNone(self.ledger.claim(102))
        with self.assertRaises(ValueError): self.ledger.pause(False)
        self.ledger.close()
        self.ledger=Ledger(self.path)
        self.assertIsNone(self.ledger.claim(103))
        with self.assertRaises(ValueError): self.ledger.pause(False)

    def test_availability_fault_is_not_security_hold(self):
        signal={"signal_id":"test-1","monitor_id":"fixture","component":"WEB",
                "kind":"HEALTH_FAILED","observed_at":101}
        result=self.ledger.apply_security_signals([signal],now=101)
        self.assertFalse(result["hold_automation"])
        self.assertIsNotNone(self.ledger.claim(102))

if __name__=="__main__":unittest.main()



def test_expired_failure_cannot_mutate_lease_and_cycle_can_continue():
    with TemporaryDirectory() as tmp:
        ledger=Ledger(Path(tmp)/"expired.sqlite")
        try:
            ledger.seed(task_inputs(*inputs(1)))
            claim=ledger.claim(100)
            late=100+LEASE_SECONDS+1
            import pytest
            with pytest.raises(ValueError,match="stale lease"):
                ledger.fail(claim,late)
            assert ledger._fail_if_current(claim,late) is False
            assert ledger.stats()["states"]["RUNNING"]==1
            new=ledger.claim(late)
            assert new["id"]==claim["id"] and new["token"]!=claim["token"]
            assert ledger._fail_if_current(claim,late+1) is False
            assert ledger.finish(new,execute(new["stage"],new["payload"]),late+1)
            assert ledger.cycle()["after"]["review_plans"]==1
        finally:
            ledger.close()


def test_checkpoint_rejects_valid_feedback_from_another_cell(tmp_path):
    import pytest
    ledger=Ledger(tmp_path/"scope.sqlite")
    try:
        rows=task_inputs(*inputs(2),feedback=True)
        ledger.seed(rows)
        # Complete both prerequisites of the first cell.
        for now in (100,102):
            claim=ledger.claim(now)
            assert ledger.finish(claim,execute(claim["stage"],claim["payload"],claim["parent"]),now+1)
        claim=ledger.claim(104)
        assert claim["stage"]=="RESEARCH_FEEDBACK"
        import json
        sibling=next(json.loads(r[4]) for r in rows if r[1]=="RESEARCH_FEEDBACK"
                     and json.loads(r[4])["cell_id"]!=claim["payload"]["cell_id"])
        wrong=execute("RESEARCH_FEEDBACK",sibling,claim["parent"])
        validate_result("RESEARCH_FEEDBACK",wrong)
        with pytest.raises(ValueError,match="feedback checkpoint scope mismatch"):
            ledger.finish(claim,wrong,105)
        assert ledger.stats()["feedback_plans"]==0
        assert ledger.finish(claim,execute(claim["stage"],claim["payload"],claim["parent"]),106)
        assert ledger.stats()["feedback_plans"]==1
    finally:
        ledger.close()


def test_parallel_interrupted_feedback_chain_matches_serial_checkpoint_results(tmp_path):
    import json
    rows=task_inputs(*inputs(4),feedback=True)
    serial=Ledger(tmp_path/"serial.sqlite")
    parallel=Ledger(tmp_path/"parallel.sqlite")
    def completed(ledger):
        return {row["id"]:json.loads(row["result"]) for row in ledger.db.execute(
            "SELECT id,result FROM task WHERE state='DONE'")}
    try:
        serial.seed(rows)
        parallel.seed(rows)
        assert serial.cycle(max_starts=12)["after"]["feedback_plans"]==4
        interrupted=parallel.claim(100)
        assert interrupted is not None
        parallel.close()
        parallel=Ledger(tmp_path/"parallel.sqlite")
        parallel.seed(rows)
        report=parallel.parallel_cycle(max_starts=12,workers=3)
        assert report["after"]["checkpointed"]==12
        assert report["after"]["feedback_plans"]==4
        assert report["peak_batch"]<=3
        assert completed(serial)==completed(parallel)
        assert parallel.parallel_cycle()["starts"]==0
        assert report["external_ai_calls"]==0 and not report["production_write"]
    finally:
        serial.close()
        parallel.close()


def test_bounded_parallel_load_isolates_faults_and_resumes_without_duplicate_checkpoints(tmp_path):
    """Forty synthetic cells, real local scheduling, no source or model access."""
    import json
    from collections import Counter
    from threading import Lock
    from hdvia_automation_control import MAX_ATTEMPTS
    q,triage=inputs(40)
    for i,row in enumerate(q["tasks"]):
        row["score"]=1-i/40
    rows=task_inputs(q,triage,feedback=True)
    assert len(rows)==120
    serial=Ledger(tmp_path/"load-reference.sqlite")
    path=tmp_path/"load-recovery.sqlite"
    parallel=Ledger(path)
    failures=Counter()
    lock=Lock()
    def faulty(stage,payload,parent=None):
        key=payload["research_task_id"]
        if stage=="SOURCE_TRIAGE" and key in {"research0","research1"}:
            with lock:
                failures[key]+=1
                n=failures[key]
            if key=="research0" or n==1:
                raise RuntimeError("synthetic isolated stage fault")
        return execute(stage,payload,parent)
    def completed(ledger):
        return {r["id"]:json.loads(r["result"]) for r in ledger.db.execute(
            "SELECT id,result FROM task WHERE state='DONE'")}
    try:
        serial.seed(rows)
        parallel.seed(rows)
        reference=serial.cycle(max_starts=120)
        assert reference["after"]["checkpointed"]==120
        assert reference["timing_scope"]=="LOCAL_PLANNING_ONLY"
        assert reference["elapsed_ms"]>=0
        with patch("hdvia_automation_control.execute",side_effect=faulty):
            first=parallel.parallel_cycle(max_starts=16,workers=4)
            assert first["starts"]==16 and first["peak_batch"]<=4
            assert first["after"]["checkpointed"]<120
            parallel.close()
            parallel=Ledger(path)
            parallel.seed(rows)
            final=parallel.parallel_cycle(max_starts=120,workers=4)
        assert failures=={"research0":MAX_ATTEMPTS,"research1":2}
        assert final["after"]["states"]=={"DONE":117,"FAILED":1,"BLOCKED":2}
        assert final["after"]["feedback_plans"]==39
        assert final["peak_batch"]<=4 and final["elapsed_ms"]>=0
        assert final["timing_scope"]=="LOCAL_PLANNING_ONLY"
        expected={r[0] for r in rows if json.loads(r[4])["research_task_id"]!="research0"}
        assert completed(parallel)=={k:v for k,v in completed(serial).items() if k in expected}
        receipts=parallel.db.execute(
            "SELECT task_id,count(*) AS n FROM event WHERE kind='CHECKPOINT_DONE' GROUP BY task_id").fetchall()
        assert len(receipts)==117 and all(row["n"]==1 for row in receipts)
        assert parallel.parallel_cycle()["starts"]==0
        assert not final["production_write"] and final["external_ai_calls"]==0
        assert final["after"]["verified_facts"]==final["after"]["published_facts"]==0
    finally:
        serial.close()
        parallel.close()
