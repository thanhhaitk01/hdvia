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


if __name__ == "__main__":
    unittest.main()
