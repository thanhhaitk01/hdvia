import unittest
from unittest.mock import patch
from knowledge_ledger import LedgerUnavailable
from production_knowledge_reader import production_read_enabled, reader_dsn, ProductionKnowledgeReader

class ProductionReaderTests(unittest.TestCase):
    def runtime_env(self):
        return {
            "VERCEL": "1", "VERCEL_ENV": "production",
            "HDVIA_PRODUCTION_LEDGER_READ": "1",
            "HDVIA_RUNTIME_DATABASE_URL": "postgresql://hdvia_runtime@ep-live-pooler.example/hdvia?sslmode=require",
            "HDVIA_PRODUCTION_KNOWLEDGE_READ_URL": "postgresql://hdvia_production_reader@ep-live.example/hdvia?sslmode=verify-full",
        }

    def test_dedicated_reader_uses_runtime_database_with_pooling(self):
        env = self.runtime_env()
        env["NEON_DATABASE_URL"] = "postgresql://owner@ep-retired.example/hdvia"
        self.assertEqual(reader_dsn(env), env["HDVIA_PRODUCTION_KNOWLEDGE_READ_URL"])
        env.pop("NEON_DATABASE_URL")
        self.assertEqual(reader_dsn(env), env["HDVIA_PRODUCTION_KNOWLEDGE_READ_URL"])

    def test_vercel_cannot_anchor_reader_on_retired_database(self):
        for runtime in ("", "  ", "not-a-connection", "postgresql://app@ep-preview.example/hdvia",
                        "postgresql://app@ep-live.example/hdvia_preview"):
            with self.subTest(runtime=runtime):
                env = self.runtime_env()
                env["NEON_DATABASE_URL"] = env["HDVIA_RUNTIME_DATABASE_URL"]
                env["HDVIA_RUNTIME_DATABASE_URL"] = runtime
                with self.assertRaises(LedgerUnavailable):
                    reader_dsn(env)

    def test_reader_requires_distinct_role_and_matching_target(self):
        for reader in ("postgresql://hdvia_runtime@ep-live.example/hdvia?sslmode=require",
                       "postgresql://hdvia_production_reader@ep-live.example/hdvia_preview?sslmode=require",
                       "postgresql://hdvia_production_reader@ep-preview.example/hdvia?sslmode=require",
                       "postgresql://hdvia_production_reader@ep-live.example/hdvia?sslmode=disable",
                       "postgresql://hdvia_production_reader@ep-live.example/hdvia?hostaddr=127.0.0.1&sslmode=require"):
            with self.subTest(reader=reader):
                env = self.runtime_env()
                env["HDVIA_PRODUCTION_KNOWLEDGE_READ_URL"] = reader
                with self.assertRaises(LedgerUnavailable):
                    reader_dsn(env)
        env = self.runtime_env()
        env["HDVIA_QA_KNOWLEDGE_DATABASE_URL"] = env["HDVIA_PRODUCTION_KNOWLEDGE_READ_URL"]
        with self.assertRaises(LedgerUnavailable):
            reader_dsn(env)

    def test_local_legacy_reference_still_works_without_vercel(self):
        env = self.runtime_env()
        del env["VERCEL"]
        env["DATABASE_URL"] = env.pop("HDVIA_RUNTIME_DATABASE_URL")
        self.assertEqual(reader_dsn(env), env["HDVIA_PRODUCTION_KNOWLEDGE_READ_URL"])

    def test_explicit_production_gate(self):
        self.assertFalse(production_read_enabled({"VERCEL_ENV":"production"}))
        self.assertFalse(production_read_enabled({"VERCEL_ENV":"preview","HDVIA_PRODUCTION_LEDGER_READ":"1"}))
        self.assertTrue(production_read_enabled({"VERCEL_ENV":"production","HDVIA_PRODUCTION_LEDGER_READ":"1"}))
    def test_missing_dedicated_reader_never_falls_back(self):
        env={"VERCEL_ENV":"production","HDVIA_PRODUCTION_LEDGER_READ":"1","NEON_DATABASE_URL":"postgresql://owner@db.example/neondb"}
        with self.assertRaises(LedgerUnavailable):
            reader_dsn(env)
    def test_no_write_interfaces(self):
        reader=object.__new__(ProductionKnowledgeReader)
        with self.assertRaises(LedgerUnavailable):
            reader.append({})
        with self.assertRaises(LedgerUnavailable):
            reader.initialize([])
