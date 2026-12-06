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

    def test_supported_database_url_names_are_detected(self):
        with patch.dict(os.environ, {"VERCEL": "1", "NEON_DATABASE_URL": "postgresql://example"}, clear=True):
            self.assertEqual(database_url(), "postgresql://example")

    def test_preview_does_not_inherit_production_database(self):
        with patch.dict(os.environ, {
            "VERCEL": "1", "VERCEL_ENV": "preview",
            "NEON_DATABASE_URL": "postgresql://qa@prod.example/hdvia"
        }, clear=True):
            self.assertEqual(database_url(), "")
            with self.assertRaisesRegex(RuntimeError, "Persistent PostgreSQL is required on Vercel"):
                connect("/tmp/hdvia-preview-must-not-fallback.db")

    def test_preview_rejects_shared_pooled_and_unpooled_endpoint(self):
        with patch.dict(os.environ, {
            "VERCEL": "1", "VERCEL_ENV": "preview",
            "NEON_DATABASE_URL": "postgresql://prod@ep-example-pooler.neon.tech/hdvia",
            "HDVIA_PREVIEW_DATABASE_URL": "postgresql://qa@ep-example.neon.tech/hdvia"
        }, clear=True):
            self.assertEqual(database_url(), "")

    def test_preview_uses_explicit_isolated_endpoint(self):
        with patch.dict(os.environ, {
            "VERCEL": "1", "VERCEL_ENV": "preview",
            "NEON_DATABASE_URL": "postgresql://prod@prod.example/hdvia",
            "HDVIA_PREVIEW_DATABASE_URL": "postgresql://qa@preview.example/hdvia_qa"
        }, clear=True):
            self.assertEqual(database_url(), "postgresql://qa@preview.example/hdvia_qa")

    def test_production_ignores_preview_override(self):
        with patch.dict(os.environ, {
            "VERCEL": "1", "VERCEL_ENV": "production",
            "NEON_DATABASE_URL": "postgresql://prod@prod.example/hdvia",
            "HDVIA_PREVIEW_DATABASE_URL": "postgresql://qa@preview.example/hdvia_qa"
        }, clear=True):
            self.assertEqual(database_url(), "postgresql://prod@prod.example/hdvia")

    def test_preview_rejects_invalid_url(self):
        with patch.dict(os.environ, {
            "VERCEL": "1", "VERCEL_ENV": "preview",
            "HDVIA_PREVIEW_DATABASE_URL": "invalid"
        }, clear=True):
            self.assertEqual(database_url(), "")


if __name__ == "__main__":
    unittest.main()
