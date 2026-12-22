import sys
import unittest
from unittest.mock import patch
from types import ModuleType
from production_knowledge_reader import reader_dsn, LedgerUnavailable


class ReaderBinding(unittest.TestCase):
    def test_bind_to_active_runtime(self):
        uri = "postgresql://hdvia_production_reader@db.example/demo?sslmode=require"
        env = dict(VERCEL_ENV="production", VERCEL="1", HDVIA_PRODUCTION_LEDGER_READ="1",
                   NEON_DATABASE_URL="postgresql://owner@db.example/demo",
                   HDVIA_PRODUCTION_KNOWLEDGE_READ_URL=uri)
        module = ModuleType("psycopg.conninfo")
        module.conninfo_to_dict = lambda _: dict(user="hdvia_production_reader",
            host="db.example", dbname="demo", sslmode="require")
        with patch.dict(sys.modules, {"psycopg.conninfo": module}):
            for host in ("", "other.example/demo", "db.example/other"):
                env["HDVIA_RUNTIME_DATABASE_URL"] = "postgresql://app@" + host if host else ""
                with self.assertRaises(LedgerUnavailable):
                    reader_dsn(env)
            env["HDVIA_RUNTIME_DATABASE_URL"] = "postgresql://app@db-pooler.example/demo"
            self.assertEqual(reader_dsn(env), uri)
