import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as hdvia_app


class EffectiveRoleDatabaseIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "identity.sqlite3"

        def connect():
            conn = sqlite3.connect(self.path)
            conn.row_factory = sqlite3.Row
            return conn

        self.connect = connect
        conn = connect()
        conn.executescript("""
            CREATE TABLE user_identity_profiles(
                user_id INTEGER PRIMARY KEY,
                account_type TEXT NOT NULL,
                verification_status TEXT NOT NULL
            );
        """)
        conn.executemany(
            "INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(?,?,?)",
            [
                (1, "GUIDE", "VERIFIED"),
                (2, "GUIDE", "PENDING"),
                (3, "GUIDE", "REJECTED"),
                (4, "GUIDE", "SUSPENDED"),
                (5, "HOTEL", "VERIFIED"),
                (6, "TRAVELER", "VERIFIED"),
                (7, "TRANSPORT", "VERIFIED"),
            ],
        )
        conn.commit()
        conn.close()

    def tearDown(self):
        self.tmp.cleanup()

    def role(self, user_id, raw_role):
        user = {"id": user_id, "role": raw_role}
        with patch.object(hdvia_app, "db", self.connect):
            return hdvia_app.effective_role(user)

    def test_verified_guide_gets_guide_role(self):
        self.assertEqual(self.role(1, "GUIDE"), "GUIDE")

    def test_pending_rejected_and_suspended_guide_are_downgraded(self):
        for user_id in (2, 3, 4):
            with self.subTest(user_id=user_id):
                self.assertEqual(self.role(user_id, "GUIDE"), "USER")

    def test_verified_partner_categories_keep_partner_role(self):
        self.assertEqual(self.role(5, "PARTNER"), "PARTNER")
        self.assertEqual(self.role(7, "PARTNER"), "PARTNER")

    def test_verified_identity_with_wrong_account_type_is_downgraded(self):
        self.assertEqual(self.role(6, "GUIDE"), "USER")
        self.assertEqual(self.role(1, "PARTNER"), "USER")

    def test_missing_identity_profile_fails_closed(self):
        self.assertEqual(self.role(99, "GUIDE"), "USER")

    def test_database_failure_fails_closed_for_privileged_non_admin(self):
        def broken_db():
            raise sqlite3.OperationalError("test database unavailable")

        with patch.object(hdvia_app, "db", broken_db):
            self.assertEqual(hdvia_app.effective_role({"id": 1, "role": "GUIDE"}), "USER")

    def test_admin_roles_do_not_depend_on_guide_partner_identity(self):
        self.assertEqual(self.role(99, "ADMIN"), "ADMIN")
        self.assertEqual(self.role(99, "SUPER_ADMIN"), "SUPER_ADMIN")


class RequestIdentityPerformanceTests(unittest.TestCase):
    def test_identity_reuse_is_request_local_and_revocation_is_rechecked(self):
        from flask import session
        from unittest.mock import Mock
        row = {"id": 42, "name": "QA", "role": "USER", "status": "ACTIVE", "session_version": 1}
        connection = Mock()
        connection.execute.return_value.fetchone.return_value = row
        db = Mock(return_value=connection)
        with patch.object(hdvia_app, "db", db):
            with hdvia_app.app.test_request_context("/"):
                session["uid"] = 42
                session["session_version"] = 1
                self.assertEqual(hdvia_app.current_user()["id"], 42)
                self.assertEqual(hdvia_app.current_user()["id"], 42)
                self.assertEqual(db.call_count, 1)
                connection.execute.return_value.fetchone.return_value = {**row, "session_version": 2}
                self.assertIsNone(hdvia_app.current_user(fresh=True))
                self.assertNotIn("uid", session)
                self.assertEqual(db.call_count, 2)
            with hdvia_app.app.test_request_context("/"):
                session["uid"] = 42
                session["session_version"] = 1
                self.assertIsNone(hdvia_app.current_user())
                self.assertEqual(db.call_count, 3)

    def test_static_request_does_not_initialize_database(self):
        with hdvia_app.app.test_request_context("/static/icons.js"):
            with patch.object(hdvia_app, "_runtime_initialized", False), patch.object(hdvia_app, "init_db") as init:
                self.assertIsNone(hdvia_app._ensure_runtime_ready())
                init.assert_not_called()

    def test_anonymous_production_home_skips_db_boot_and_reports_timing(self):
        with patch.dict("os.environ", {"VERCEL_ENV": "production"}), patch.object(hdvia_app, "database_url", return_value="configured"), patch.object(hdvia_app, "_runtime_initialized", False), patch.object(hdvia_app, "init_db") as init, patch.object(hdvia_app, "db") as db:
            with hdvia_app.app.test_client() as client:
                response = client.get("/")
                self.assertEqual(response.status_code, 200)
                self.assertIn("app;dur=", response.headers["Server-Timing"])
                self.assertNotIn("db_connect", response.headers["Server-Timing"])
                self.assertIn("no-store", response.headers["Cache-Control"])
            init.assert_not_called()
            db.assert_not_called()

    def test_signed_in_postgres_home_checks_readiness_without_initializing(self):
        from flask import g, session
        with (
            patch.dict("os.environ", {"VERCEL_ENV": "production"}),
            patch.object(hdvia_app, "database_url", return_value="configured"),
            patch.object(hdvia_app, "init_db") as init,
            patch.object(hdvia_app, "db") as checked_db,
        ):
            with hdvia_app.app.test_request_context("/"):
                session["uid"] = 42
                hdvia_app._ensure_runtime_ready()
                init.assert_not_called()
                checked_db.assert_called_once()
                self.assertIs(g.runtime_db, checked_db.return_value)

    def test_db_timing_is_request_local(self):
        from flask import request
        with patch.object(hdvia_app, "persistent_db_connect", return_value=object()):
            with hdvia_app.app.test_request_context("/"):
                request.environ["hdvia.performance"] = {"start": hdvia_app.time.perf_counter(), "db_connect_ms": 0.0, "db_connect_count": 0}
                hdvia_app.db()
                self.assertEqual(request.environ["hdvia.performance"]["db_connect_count"], 1)
            with hdvia_app.app.test_request_context("/"):
                self.assertNotIn("hdvia.performance", request.environ)


if __name__ == "__main__":
    unittest.main()
