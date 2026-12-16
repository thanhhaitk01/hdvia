import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from hdvia_automation_control import Ledger,task_inputs
from hdvia_checkpoint_recovery import export_checkpoint,restore_check,verify,sha
from test_hdvia_automation_control import inputs

class RecoveryTests(unittest.TestCase):
    def test_empty_checkpoint_restore_allows_first_intake(self):
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"empty.sqlite";dst=Path(tmp)/"copy.sqlite"
            l=Ledger(src);l.seed([]);l.close()
            manifest=export_checkpoint(src,dst,[])
            self.assertEqual(restore_check(dst,manifest,[])["checkpointed"],0)
            self.assertFalse(manifest["resume_authorized"])
            l=Ledger(dst)
            try:
                l.seed(task_inputs(*inputs(1),feedback=True))
                self.assertEqual(l.parallel_cycle()["after"]["feedback_plans"],1)
            finally:l.close()

    def test_swapped_attempt_receipts_not_accepted(self):
        rows=task_inputs(*inputs(1),feedback=True)
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.sqlite"
            l=Ledger(src);l.seed(rows);l.cycle(max_starts=1);l.close()
            with sqlite3.connect(src) as db:
                db.execute("UPDATE event SET task_id=? WHERE kind='CLAIMED'",(rows[1][0],))
            with self.assertRaisesRegex(ValueError,"task attempt event mismatch"):
                verify(src,rows)

    def test_backup_restore_and_continue(self):
        q,t=inputs()
        rows=task_inputs(q,t,feedback=True)
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.sqlite";dst=Path(tmp)/"backup.sqlite"
            l=Ledger(src);l.seed(rows);l.cycle(max_starts=5);l.close()
            manifest=export_checkpoint(src,dst,rows)
            self.assertEqual(manifest["checkpointed"],5)
            self.assertEqual(restore_check(dst,manifest,rows)["claims"],5)
            src.unlink()
            l=Ledger(dst);l.seed(rows)
            self.assertEqual(l.cycle(max_starts=12)["starts"],7)
            self.assertEqual(l.cycle()["starts"],0)
            l.close()
            self.assertEqual(verify(dst,rows)["checkpointed"],12)
    def test_tampering_and_changed_identity_rejected(self):
        q,t=inputs()
        rows=task_inputs(q,t,feedback=True)
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.sqlite";dst=Path(tmp)/"backup.sqlite"
            l=Ledger(src);l.seed(rows);l.cycle(max_starts=1);l.close()
            manifest=export_checkpoint(src,dst,rows)
            with sqlite3.connect(dst) as db:
                db.execute("UPDATE task SET result=? WHERE state='DONE'",(json.dumps({"verified_facts":1}),))
            with self.assertRaises(ValueError):restore_check(dst,manifest,rows)
            with self.assertRaises(ValueError):verify(dst,rows)
            with self.assertRaises(ValueError):restore_check(dst,{**manifest,"sha256":sha(dst)},rows)
            with self.assertRaises(ValueError):verify(src,rows[:-1])
    def test_active_lease_cannot_be_exported(self):
        q,t=inputs()
        rows=task_inputs(q,t,feedback=True)
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.sqlite";dst=Path(tmp)/"backup.sqlite"
            l=Ledger(src);l.seed(rows);l.claim(100);l.close()
            with self.assertRaises(ValueError):export_checkpoint(src,dst,rows)

    def test_security_latch_and_outbox_not_resumable(self):
        q,t=inputs()
        rows=task_inputs(q,t,feedback=True)
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.sqlite";dst=Path(tmp)/"backup.sqlite"
            l=Ledger(src);l.seed(rows)
            l.apply_security_signals([{"signal_id":"fixture","monitor_id":"test",
                "component":"WORKER","kind":"INTEGRITY_ALERT","observed_at":100}],now=100)
            l.close()
            with self.assertRaises(ValueError):export_checkpoint(src,dst,rows)
            self.assertFalse(dst.exists())

    def test_missing_fault_or_outbox_security_state_rejected(self):
        q,t=inputs()
        rows=task_inputs(q,t,feedback=True)
        with TemporaryDirectory() as tmp:
            for n,statement in enumerate((
                "DELETE FROM control WHERE key='security_latch'",
                "UPDATE control SET value='1' WHERE key='security_intake_fault'",
                "UPDATE control SET value='1' WHERE key='paused'",
                "DROP TABLE security_alert_outbox")):
                src=Path(tmp)/f"fixture-{n}.sqlite"
                l=Ledger(src);l.seed(rows);l.close()
                with sqlite3.connect(src) as db:db.execute(statement)
                with self.assertRaises(ValueError):verify(src,rows)

    def test_clean_historical_backup_is_not_current_security_clearance(self):
        q,t=inputs()
        rows=task_inputs(q,t,feedback=True)
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.sqlite";dst=Path(tmp)/"backup.sqlite"
            l=Ledger(src);l.seed(rows);l.close()
            manifest=export_checkpoint(src,dst,rows)
            result=restore_check(dst,manifest,rows)
            self.assertTrue(result["snapshot_security_clear"])
            self.assertFalse(result["current_independent_security_verified"])
            self.assertFalse(result["resume_authorized"])

if __name__=="__main__":unittest.main()
