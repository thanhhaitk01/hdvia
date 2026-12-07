import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from hdvia_automation_control import Ledger,task_inputs
from hdvia_checkpoint_recovery import export_checkpoint,restore_check,verify,sha
from test_hdvia_automation_control import inputs

class RecoveryTests(unittest.TestCase):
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
if __name__=="__main__":unittest.main()
