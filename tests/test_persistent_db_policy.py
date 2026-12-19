import os
import tempfile
import unittest
from unittest.mock import patch

from persistent_db import connect, database_url


class PersistentDatabasePolicyTests(unittest.TestCase):
    def test_vercel_without_database_url_fails_closed(self):
        with patch.dict(os.environ, {"VERCEL": "1"}, clear=True):
            self.assertEqual(database_url(), "")
            with self.assertRaisesRegex(RuntimeError, "Persistent PostgreSQL is required on Vercel"):
                connect("/tmp/hdvia-test.db")

    def test_local_development_can_use_sqlite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "hdvia.db")
            with patch.dict(os.environ, {}, clear=True):
                connection = connect(path)
                try:
                    connection.execute("CREATE TABLE policy_test (id INTEGER PRIMARY KEY)")
                    connection.execute("INSERT INTO policy_test(id) VALUES(?)", (1,))
                    connection.commit()
                    self.assertEqual(connection.execute("SELECT id FROM policy_test").fetchone()[0], 1)
                finally:
                    connection.close()

    def test_preview_cannot_fall_back_to_production_database(self):
        with patch.dict(os.environ, {"VERCEL":"1", "VERCEL_ENV":"preview", "NEON_DATABASE_URL":"postgresql://production.example/hdvia"}, clear=True):
            self.assertEqual(database_url(), "")
            with self.assertRaisesRegex(RuntimeError, "Isolated preview PostgreSQL"):
                connect("/tmp/hdvia-preview-test.db")

    def test_local_database_url_names_are_detected(self):
        with patch.dict(os.environ, {"NEON_DATABASE_URL": "postgresql://example"}, clear=True):
            self.assertEqual(database_url(), "postgresql://example")

    def test_vercel_requires_the_dedicated_runtime_url(self):
        env = {"VERCEL": "1", "NEON_DATABASE_URL": "postgresql://example"}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(database_url(), "")
            os.environ["HDVIA_RUNTIME_DATABASE_URL"] = "postgresql://runtime.example"
            self.assertEqual(database_url(), "postgresql://runtime.example")


if __name__ == "__main__":
    unittest.main()
