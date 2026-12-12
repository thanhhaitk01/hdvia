"""Behavioral contract for the single HDVIA session, without network or a real DB."""
import sqlite3
from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock, patch

from flask import request, session
import app as hdvia_app


class UnifiedSessionTests(TestCase):
    def setUp(self):
        self.row = {"id": 42, "name": "Session QA", "role": "USER",
                    "status": "ACTIVE", "session_version": 1}
        self.connection = Mock()
        self.connection.execute.return_value.fetchone.return_value = dict(self.row)
        self.db = Mock(return_value=self.connection)

    def test_session_policy_and_establishment(self):
        self.assertEqual(hdvia_app.app.permanent_session_lifetime, timedelta(days=30))
        self.assertIs(hdvia_app.app.config["SESSION_REFRESH_EACH_REQUEST"], True)
        self.assertIs(hdvia_app.app.config["SESSION_COOKIE_HTTPONLY"], True)
        with hdvia_app.app.test_request_context("/"):
            hdvia_app.establish_session(self.row)
            self.assertTrue(session.permanent)
            self.assertEqual(session["uid"], 42)
            self.assertEqual(session["session_version"], 1)
            self.assertEqual(session["user_snapshot"], hdvia_app._user_snapshot(self.row))

    def test_request_local_identity_and_fresh_revocation_check(self):
        with patch.object(hdvia_app, "db", self.db):
            with hdvia_app.app.test_request_context("/"):
                hdvia_app.establish_session(self.row)
                self.assertEqual(hdvia_app.current_user()["id"], 42)
                self.assertEqual(hdvia_app.current_user()["id"], 42)
                self.assertEqual(self.db.call_count, 1)
                self.connection.execute.return_value.fetchone.return_value = {
                    **self.row, "session_version": 2}
                self.assertIsNone(hdvia_app.current_user(fresh=True))
                self.assertNotIn("uid", session)
                self.assertNotIn("user_snapshot", session)
                self.assertEqual(self.db.call_count, 2)
            with hdvia_app.app.test_request_context("/"):
                hdvia_app.establish_session(self.row)
                self.assertIsNone(hdvia_app.current_user())
                self.assertEqual(self.db.call_count, 3)

    def test_snapshot_is_not_authentication_fallback(self):
        with hdvia_app.app.test_request_context("/"):
            hdvia_app.establish_session(self.row)
            with patch.object(hdvia_app, "db", side_effect=sqlite3.OperationalError("QA unavailable")) as db, \
                 patch.object(hdvia_app.time, "sleep", return_value=None):
                self.assertIsNone(hdvia_app.current_user())
                self.assertEqual(db.call_count, 2)
            self.assertNotIn("uid", session)
            self.assertNotIn("user_snapshot", session)

    def test_logout_clears_session_even_when_audit_is_unavailable(self):
        with hdvia_app.app.test_request_context("/logout"):
            hdvia_app.establish_session(self.row)
            request.environ["hdvia.request_identity"] = ((42, 1), self.row)
            with patch.object(hdvia_app, "db", side_effect=sqlite3.OperationalError("QA unavailable")):
                response = hdvia_app.logout()
            self.assertIn(response.status_code, (301, 302, 303))
            self.assertFalse(dict(session))
            self.assertNotIn("hdvia.request_identity", request.environ)
            self.assertIsNone(hdvia_app.current_user())
