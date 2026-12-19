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


    def test_application_partial_migration_preserves_existing_journey(self):
        import sqlite3
        from db_migrations import apply_migrations
        from qa.production_storage_preflight import assess_application,APPLICATION_COLUMNS
        db=sqlite3.connect(":memory:")
        db.row_factory=sqlite3.Row
        try:
            db.execute("CREATE TABLE users(id INTEGER PRIMARY KEY)")
            db.execute("CREATE TABLE journeys(id INTEGER PRIMARY KEY,user_id INTEGER,conversation_request_key TEXT)")
            db.execute("INSERT INTO users(id) VALUES(1)")
            db.execute("INSERT INTO journeys(id,user_id,conversation_request_key) VALUES(1,1,'existing-key')")
            before=assess_application(columns={"users":{"id"},"journeys":{"id","user_id","conversation_request_key"}})
            self.assertEqual(before["state"],"APPLICATION_MIGRATION_REQUIRED")
            self.assertIn("conversation_request_digest",before["missing_columns"]["journeys"])
            self.assertFalse(before["migration_authorized"])
            db.commit()
            completed=apply_migrations(db,now=lambda:"2026-01-01T00:00:00Z")
            self.assertEqual(len(completed),7)
            self.assertIn("20261219_002",completed)
            db.commit()
            self.assertEqual(db.execute("SELECT conversation_request_key FROM journeys").fetchone()[0],"existing-key")
            columns={name:{r["name"] for r in db.execute("PRAGMA table_info("+name+")")}
                     for name in APPLICATION_COLUMNS}
            indexes={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            versions={r[0] for r in db.execute("SELECT version FROM schema_migrations")}
            report=assess_application(columns=columns,indexes=indexes,applied_versions=versions)
            self.assertTrue(report["schema_present"])
            self.assertFalse(report["authenticated_http_tested"])
            self.assertFalse(report["release_authorized"])
            self.assertEqual(apply_migrations(db,now=lambda:"2026-01-01T00:00:00Z"),[])
        finally:
            db.close()
