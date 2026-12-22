import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import app as hdvia_app


class AccountDeletionTombstoneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "account-deletion.sqlite3"

        def connect():
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            return conn

        self.connect = connect
        conn = connect()
        conn.executescript("""
            CREATE TABLE users(
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL,
                email TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL,
                status TEXT NOT NULL, created_at TEXT NOT NULL, session_version INTEGER NOT NULL
            );
            CREATE TABLE user_identity_profiles(
                user_id INTEGER PRIMARY KEY, account_type TEXT, verification_status TEXT,
                verified_at TEXT, verified_by INTEGER, note TEXT
            );
            CREATE TABLE user_profile_metadata(
                user_id INTEGER PRIMARY KEY, area TEXT, languages TEXT, specialties TEXT,
                experience_years TEXT, markets TEXT, profile_completion INTEGER, updated_at TEXT
            );
            CREATE TABLE social_accounts(
                id INTEGER PRIMARY KEY, user_id INTEGER, provider TEXT, provider_user_id TEXT,
                provider_email TEXT, created_at TEXT, last_login_at TEXT
            );
            CREATE TABLE account_tombstones(
                id INTEGER PRIMARY KEY, user_id INTEGER, original_name TEXT, original_phone TEXT,
                original_email TEXT, original_role TEXT, original_status TEXT,
                original_profile_json TEXT, social_identities_json TEXT, deletion_type TEXT,
                permanent_ban INTEGER, deleted_at TEXT, deleted_by INTEGER
            );
            CREATE TABLE account_events(
                id INTEGER PRIMARY KEY, user_id INTEGER, action TEXT, detail TEXT, created_at TEXT
            );
            CREATE TABLE journeys(id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT);
            CREATE TABLE journey_feedback(id INTEGER PRIMARY KEY, user_id INTEGER, journey_id INTEGER,
                comment TEXT, FOREIGN KEY(journey_id) REFERENCES journeys(id));
            CREATE TABLE audit_logs(id INTEGER PRIMARY KEY, actor_id INTEGER, action TEXT,
                target_type TEXT, target_id INTEGER, detail TEXT, ip TEXT, created_at TEXT);
            CREATE TABLE guide_applications(id INTEGER PRIMARY KEY, user_id INTEGER, card_image TEXT);
        """)
        conn.execute(
            "INSERT INTO users VALUES(1,?,?,?,?,?,?,?,?)",
            ("Nguyen Van A", "0900000000", "a@example.test", "sensitive-password-verifier",
             "GUIDE", "ACTIVE", "2026-01-01T00:00:00Z", 3),
        )
        conn.execute(
            "INSERT INTO user_identity_profiles VALUES(1,'GUIDE','VERIFIED','2026-01-01',9,'verified')"
        )
        conn.execute(
            "INSERT INTO social_accounts VALUES(1,1,'google','provider-subject','a@example.test','2026-01-01','2026-01-02')"
        )
        from quick_incident_repository import create_schema
        create_schema(conn)
        from narration_drafts import create_schema as create_narration_schema
        create_narration_schema(conn)
        conn.execute("INSERT INTO narration_drafts VALUES(?,?,?,?,?,?)",
                     (1, "qa-draft", "qa-version", "Bản thảo QA", "Nội dung QA", "2026-12-14T00:00:00+00:00"))
        conn.execute("INSERT INTO guide_applications VALUES(1,1,'inline-jpeg:synthetic-image')")
        conn.execute("INSERT INTO guide_applications VALUES(2,2,'inline-jpeg:other-synthetic-image')")
        conn.execute("INSERT INTO private_system_reports(user_id,request_id,kind,component,received_at) VALUES(?,?,?,?,?)",
                     (1,"00000000-0000-4000-8000-000000000001","RESPONSE","AI","2026-12-14T00:00:00+00:00"))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_deleted_account_tombstone_does_not_retain_password_hash(self):
        with patch.object(hdvia_app, "db", self.connect):
            self.assertTrue(hdvia_app.delete_account(1, deleted_by=1))

        conn = self.connect()
        row = conn.execute("SELECT original_profile_json FROM account_tombstones WHERE user_id=1").fetchone()
        live = conn.execute("SELECT password_hash,status,phone FROM users WHERE id=1").fetchone()
        reports = conn.execute("SELECT count(*) FROM private_system_reports WHERE user_id=1").fetchone()[0]
        drafts = conn.execute("SELECT count(*) FROM narration_drafts WHERE user_id=1").fetchone()[0]
        images = [row[0] for row in conn.execute("SELECT card_image FROM guide_applications ORDER BY id")]
        conn.close()
        self.assertEqual(reports, 0)
        self.assertEqual(drafts, 0)
        self.assertEqual(images, ["", "inline-jpeg:other-synthetic-image"])

        tombstone = json.loads(row["original_profile_json"])
        self.assertNotIn("password_hash", tombstone["user"])
        self.assertEqual(tombstone["user"]["role"], "GUIDE")
        self.assertEqual(tombstone["profile"]["user_identity_profiles"]["verification_status"], "VERIFIED")
        self.assertEqual(live["password_hash"], "")
        self.assertEqual(live["status"], "DELETED")
        self.assertEqual(live["phone"], "")


    def _list_members(self, view, role):
        with patch.object(hdvia_app, "db", self.connect), \
             patch.object(hdvia_app, "current_user", return_value={"id": 9999, "role": role}), \
             patch.object(hdvia_app, "render_template", side_effect=lambda template, rows: rows):
            return view()

    def _add_members(self, people):
        with self.connect() as conn:
            conn.execute("ALTER TABLE users ADD COLUMN trust_level TEXT DEFAULT 'L1'")
            conn.executemany(
                "INSERT INTO users(id,name,phone,email,password_hash,role,status,created_at,session_version)"
                " VALUES(?,?,'',?,'','USER',?,'2026-01-01',1)",
                [(uid, f"QA {uid}", f"qa-{uid}@example.invalid", status) for uid, status in people],
            )
        conn.close()

    def test_removed_members_excluded_without_losing_deletion_records(self):
        self._add_members([(2,"ACTIVE"), (3,"PENDING"), (4,"SUSPENDED"), (5,"ACTIVE")])
        with patch.object(hdvia_app, "db", self.connect):
            self.assertTrue(hdvia_app.delete_account(1, deleted_by=1))
            self.assertTrue(hdvia_app.delete_account(2, deleted_by=9999, permanent_ban=True,
                                                     deletion_type="ADMIN_DELETED", admin_role="ADMIN"))
            self.assertTrue(hdvia_app._check_registration_allowed("a@example.test"))
            self.assertFalse(hdvia_app._check_registration_allowed("qa-2@example.invalid"))
        for role in ("ADMIN", "SUPER_ADMIN"):
            for view in (hdvia_app.admin_users, hdvia_app.admin_verification):
                with self.subTest(role=role, view=view.__name__):
                    rows = self._list_members(view, role)
                    self.assertEqual([(r["id"], r["status"]) for r in rows],
                                     [(5, "ACTIVE"), (4, "SUSPENDED"), (3, "PENDING")])
        conn = self.connect()
        self.addCleanup(conn.close)
        self.assertEqual([tuple(row) for row in conn.execute(
            "SELECT user_id,deletion_type,permanent_ban FROM account_tombstones ORDER BY user_id"
        )], [(1,"SELF_DELETED",0), (2,"ADMIN_DELETED",1)])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM account_events WHERE action='ACCOUNT_DELETED'").fetchone()[0], 2)

    def test_deleted_rows_excluded_before_admin_listing_limit(self):
        self._add_members([(n, "DELETED") for n in range(2, 503)])
        for view in (hdvia_app.admin_users, hdvia_app.admin_verification):
            with self.subTest(view=view.__name__):
                rows = self._list_members(view, "ADMIN")
                self.assertEqual([row["id"] for row in rows], [1])
                self.assertEqual(rows[0]["verification_status"], "VERIFIED")

    def _two_owners(self):
        self._add_members([(2, "ACTIVE")])
        with self.connect() as c:
            c.executescript("""
                INSERT INTO journeys VALUES (1,1,'private one'),(2,2,'private two'),(3,1,'private three');
                INSERT INTO journey_feedback VALUES (1,1,1,'one'),(2,2,2,'two'),(3,1,NULL,'draft');
                INSERT INTO audit_logs VALUES
                  (1,1,'JOURNEY_ANALYZED','JOURNEY',1,'private','old','1'),
                  (2,1,'CHAT_MESSAGE','CONVERSATION',1,'text','old','2'),
                  (3,2,'JOURNEY_ANALYZED','JOURNEY',2,'other','other','3'),
                  (4,1,'ROLE_CHANGE','ACCOUNT',1,'keep','keep','4');
            """)
        c.close()

    def test_self_delete_only_erases_own_journeys_and_minimizes_traces(self):
        self._two_owners()
        with patch.object(hdvia_app, "db", self.connect):
            self.assertTrue(hdvia_app.delete_account(1, deleted_by=1))
            self.assertFalse(hdvia_app.delete_account(1, deleted_by=1))
        c = self.connect()
        self.addCleanup(c.close)
        for table in ("journeys", "journey_feedback"):
            self.assertEqual([r[0] for r in c.execute(f"SELECT id FROM {table}")], [2])
        self.assertEqual([tuple(r) for r in c.execute(
            "SELECT target_id,detail,ip FROM audit_logs ORDER BY id")],
            [(None,"",""),(None,"",""),(2,"other","other"),(1,"keep","keep")])
        row = c.execute("SELECT * FROM account_tombstones WHERE user_id=1").fetchone()
        for key in ("original_email", "original_phone", "original_name"):
            self.assertEqual(row[key], "")
        self.assertEqual(json.loads(row["social_identities_json"]), [])
        self.assertNotIn("a@example.test",row["original_profile_json"])
        self.assertEqual(c.execute("SELECT COUNT(*) FROM account_events WHERE action='ACCOUNT_DELETED'").fetchone()[0],1)

    def test_failed_cleanup_rolls_back_the_entire_deletion(self):
        self._two_owners()
        c = self.connect()
        self.addCleanup(c.close)
        c.execute("CREATE TRIGGER fail_purge BEFORE DELETE ON journeys BEGIN SELECT RAISE(ABORT,'fixture'); END")
        c.commit()
        with patch.object(hdvia_app,"db",self.connect), self.assertRaises(sqlite3.IntegrityError):
            hdvia_app.delete_account(1, deleted_by=1)
        self.assertEqual(c.execute("SELECT status FROM users WHERE id=1").fetchone()[0],"ACTIVE")
        for table, n in (("journeys",3),("journey_feedback",3),("account_tombstones",0),("account_events",0)):
            self.assertEqual(c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],n)

    def test_admin_removal_does_not_run_the_self_deletion_policy(self):
        self._two_owners()
        with patch.object(hdvia_app,"db",self.connect):
            with self.assertRaises(PermissionError):
                hdvia_app.delete_account(1,deleted_by=2)
            self.assertTrue(hdvia_app.delete_account(1,deleted_by=9,permanent_ban=True,
                                                     deletion_type="ADMIN_DELETED", admin_role="ADMIN"))
            self.assertFalse(hdvia_app._check_registration_allowed("a@example.test"))
        c = self.connect()
        self.addCleanup(c.close)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM journeys").fetchone()[0],3)


    def _account_audit_rows(self):
        self._two_owners()
        with self.connect() as c:
            c.executescript("""
                INSERT INTO audit_logs VALUES
                    (10,1,'USER_REGISTERED_LOCAL','USER',1,'EMAIL','old','time'),
                    (11,1,'USER_REGISTERED_SOCIAL','USER',1,'google','old','time'),
                    (12,1,'LOGIN',NULL,NULL,'','old','time'),
                    (13,1,'LOGIN_SOCIAL','USER',1,'google','old','time'),
                    (14,1,'LOGOUT',NULL,NULL,'','old','time'),
                    (15,1,'POLICIES_ACCEPTED','USER',1,'policy-v42','old','time'),
                    (16,2,'LOGIN',NULL,NULL,'','other','time'),
                    (17,1,'PASSWORD_RESET','USER',1,'reset','keep','time');
                CREATE TABLE auth_attempts(id INTEGER PRIMARY KEY, identity TEXT, ip TEXT,
                                           success INTEGER, created_at TEXT);
            """)
        c.close()

    @patch.dict(os.environ, {"HDVIA_SELF_DELETE_ACCOUNT_IP":"1"})
    def test_opt_in_removes_six_own_account_ips_without_clearing_rate_limits(self):
        self._account_audit_rows()
        with patch.object(hdvia_app, "db", self.connect):
            for _ in range(8):
                hdvia_app.record_auth_attempt("a@example.test","old",False)
            self.assertTrue(hdvia_app.auth_rate_limited("a@example.test","old"))
            self.assertTrue(hdvia_app.delete_account(1, deleted_by=1))
            self.assertTrue(hdvia_app.auth_rate_limited("a@example.test","old"))
        c=self.connect()
        self.addCleanup(c.close)
        self.assertEqual([r[0] for r in c.execute(
            "SELECT ip FROM audit_logs WHERE id>=10 ORDER BY id")], [""]*6+["other","keep"])
        self.assertEqual(tuple(c.execute(
            "SELECT actor_id,detail,created_at,target_id FROM audit_logs WHERE id=15").fetchone()),
            (1,"policy-v42","time",1))
        self.assertEqual(c.execute("SELECT count(*) FROM auth_attempts").fetchone()[0],8)
        with patch.dict(os.environ, {"HDVIA_SELF_DELETE_ACCOUNT_IP":"0"}):
            c.execute("INSERT INTO audit_logs VALUES (18,1,'LOGOUT',NULL,NULL,'','late','time')")
            c.execute("INSERT INTO audit_logs VALUES (19,1,'ROLE_CHANGE','USER',1,'admin','keep','time')")
            c.commit()
        self.assertEqual([r[0] for r in c.execute(
            "SELECT ip FROM audit_logs WHERE id>=18 ORDER BY id")], ["","keep"])

    @patch.dict(os.environ, {"HDVIA_SELF_DELETE_ACCOUNT_IP":"0"})
    def test_no_account_ip_backfill_or_implicit_opt_in(self):
        self._account_audit_rows()
        with patch.object(hdvia_app, "db", self.connect):
            self.assertTrue(hdvia_app.delete_account(1, deleted_by=1))
            with patch.dict(os.environ, {"HDVIA_SELF_DELETE_ACCOUNT_IP":"1"}):
                self.assertTrue(hdvia_app.delete_account(2, deleted_by=2))
        c=self.connect()
        self.addCleanup(c.close)
        c.execute("INSERT INTO audit_logs VALUES (18,1,'LOGOUT',NULL,NULL,'','late','time')")
        self.assertEqual([r[0] for r in c.execute(
            "SELECT ip FROM audit_logs WHERE id>=10 ORDER BY id")], ["old"]*6+["","keep","late"])

    @patch.dict(os.environ, {"HDVIA_SELF_DELETE_ACCOUNT_IP":"1"})
    def test_account_ip_failure_rolls_back_all_operations(self):
        self._account_audit_rows()
        c=self.connect()
        self.addCleanup(c.close)
        c.execute("""CREATE TRIGGER fail_audit BEFORE UPDATE OF ip ON audit_logs
                   WHEN OLD.action='LOGIN' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        c.commit()
        with patch.object(hdvia_app, "db", self.connect), self.assertRaises(sqlite3.IntegrityError):
            hdvia_app.delete_account(1,deleted_by=1)
        self.assertEqual(c.execute("SELECT status FROM users WHERE id=1").fetchone()[0],"ACTIVE")
        self.assertEqual(c.execute("SELECT COUNT(*) FROM journeys WHERE user_id=1").fetchone()[0],2)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM account_tombstones").fetchone()[0],0)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM audit_logs WHERE ip='old'").fetchone()[0],8)

    @patch.dict(os.environ, {"HDVIA_SELF_DELETE_ACCOUNT_IP":"1"})
    def test_admin_workflow_and_admin_events_remain_unchanged(self):
        self._account_audit_rows()
        with self.connect() as c:
            c.execute("UPDATE users SET role='ADMIN' WHERE id=2")
        c.close()
        with patch.object(hdvia_app, "db", self.connect):
            self.assertTrue(hdvia_app.delete_account(1, deleted_by=2,
                            deletion_type='ADMIN_DELETED', admin_role='ADMIN'))
            self.assertTrue(hdvia_app.delete_account(2,deleted_by=2))
        c=self.connect()
        self.addCleanup(c.close)
        self.assertEqual([r[0] for r in c.execute(
            "SELECT ip FROM audit_logs WHERE id>=10 ORDER BY id")], ["old"]*6+["other","keep"])

    def test_optional_pg_guards_must_be_present_to_opt_in(self):
        db=Mock(backend="postgres")
        db.execute.return_value.fetchone.return_value=(False,)
        with self.assertRaises(hdvia_app.JourneyCleanupUnavailable):
            hdvia_app._prepare_account_ip_cleanup(db)
        db.execute.return_value.fetchone.return_value=(True,)
        hdvia_app._prepare_account_ip_cleanup(db)
        db.execute.assert_called_with(
            "SELECT pg_catalog.set_config('hdvia.remove_self_account_ip', 'v1', true)")
        with self.assertRaises(hdvia_app.JourneyCleanupUnavailable):
            hdvia_app._verify_account_ip_cleanup(db,1)

if __name__ == "__main__":
    unittest.main()
