import unittest
from unittest.mock import patch
from knowledge_ledger import LedgerUnavailable
from production_knowledge_reader import production_read_enabled, reader_dsn, ProductionKnowledgeReader

class ProductionReaderTests(unittest.TestCase):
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
