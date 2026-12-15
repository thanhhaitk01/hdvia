import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from scripts.official_learning_tick import run,due,STATE
from qa.production_storage_preflight import assess,RELATIONS,FUNCTIONS

class ProductionStoragePreflightTests(unittest.TestCase):
    def test_absent_schema_never_grants_migration(self):
        report=assess(Path(__file__).resolve().parents[1])
        self.assertEqual(report["state"],"MIGRATION_REQUIRED")
        self.assertEqual(len(report["migration_sha256"]),3)
        self.assertFalse(report["migration_authorized"])
        self.assertFalse(report["runtime_enabled"])

    def test_present_schema_not_runtime_acceptance(self):
        report=assess(Path(__file__).resolve().parents[1],relations=RELATIONS,functions=FUNCTIONS)
        self.assertTrue(report["schema_present"])
        self.assertFalse(report["release_authorized"])
        self.assertFalse(report["runtime_enabled"])

    def test_hourly_owner_checkpoint(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        calls=[]
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(run(root,clock=now,runner=calls.append)["executed"],2)
            self.assertEqual(run(root,clock=now+timedelta(minutes=59),runner=calls.append)["executed"],0)
            self.assertEqual(run(root,clock=now+timedelta(hours=1),runner=calls.append)["executed"],2)
            self.assertEqual(len(calls),4)
            with self.assertRaises(ValueError):
                run(root,clock=now,runner=calls.append)

    def test_failed_rotation_does_not_commit_checkpoint(self):
        def fail(module):
            raise RuntimeError("fixture")
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(RuntimeError):
                run(root,clock=datetime.now(timezone.utc),runner=fail)
            self.assertFalse((Path(root)/STATE).exists())
