"""Production snapshot verifies permissions on every bounded read, without a duplicate transaction."""
import unittest
from threading import Lock

from knowledge_ledger import LedgerUnavailable
from production_knowledge_reader import ProductionKnowledgeReader

ROLE = ("hdvia_production_reader", False, False, False, False, False)
VERSION = ("epoch", 1)


class FakeDriver:
    class Error(Exception):
        pass

    def __init__(self):
        self.role = ROLE
        self.version = VERSION
        self.fail_authority = False
        self.connections = []

    def connect(self, *args, **kwargs):
        connection = FakeConnection(self)
        self.connections.append(connection)
        return connection


class FakeConnection:
    def __init__(self, driver):
        self.driver = driver
        self.calls = []
        self.rollbacks = 0
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def execute(self, sql, *args):
        self.calls.append(sql)
        self.result = None
        if "FROM pg_roles" in sql:
            if self.driver.fail_authority:
                raise FakeDriver.Error("simulated timeout")
            self.result = self.driver.role
        elif "FROM hdvia_knowledge.ledger_version" in sql:
            self.result = self.driver.version
        elif "FROM hdvia_knowledge.current_claim" in sql:
            self.result = [("test:claim", self.driver.version[1], {"status": "VERIFIED"})]
        return self

    def fetchone(self):
        return self.result

    def __iter__(self):
        return iter(self.result)

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class ProductionSnapshotTransactionTest(unittest.TestCase):
    def setUp(self):
        self.reader = object.__new__(ProductionKnowledgeReader)
        self.reader._driver = FakeDriver()
        self.reader._dsn = "fixture-only"
        self.reader._lock = Lock()
        self.reader._version = None
        self.reader._rows = ()

    def test_cold_and_warm_verify_within_same_bounded_read(self):
        first = self.reader.snapshot()
        second = self.reader.snapshot()
        self.assertEqual(first, second)
        cold, warm = self.reader._driver.connections
        for conn in (cold, warm):
            self.assertEqual(conn.calls[0],
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            self.assertEqual(conn.calls[1:3], ["SET LOCAL statement_timeout = '2s'",
                                               "SET LOCAL lock_timeout = '1s'"])
            self.assertIn("FROM pg_roles", conn.calls[3])
            self.assertIn("ledger_version", conn.calls[4])
            self.assertEqual(conn.rollbacks, 0)
            self.assertTrue(conn.closed)
        self.assertIn("current_claim", cold.calls[5])
        self.assertEqual(len(warm.calls), 5)

    def test_changed_generation_reads_new_rows(self):
        first = self.reader.snapshot()
        self.reader._driver.version = ("epoch", 2)
        self.assertNotEqual(first, self.reader.snapshot())
        self.assertIn("current_claim", self.reader._driver.connections[-1].calls[-1])

    def test_permission_loss_or_timeout_never_returns_warm_cache(self):
        for change in ("role", "timeout"):
            with self.subTest(change=change):
                self.reader._driver.role = ROLE
                self.reader._driver.fail_authority = False
                self.assertTrue(self.reader.snapshot())
                if change == "role":
                    self.reader._driver.role = ("wrong_role", False, False, False, False, False)
                else:
                    self.reader._driver.fail_authority = True
                with self.assertRaises(LedgerUnavailable):
                    self.reader.snapshot()
                conn = self.reader._driver.connections[-1]
                self.assertFalse(any("ledger_version" in sql or "current_claim" in sql for sql in conn.calls))
                self.assertIsNone(self.reader._version)
                self.assertEqual(self.reader._rows, ())
                self.assertTrue(conn.closed)

    def test_other_reader_paths_still_verify_permissions(self):
        conn = self.reader._connect()
        self.assertEqual(conn.calls[0], "SET TRANSACTION READ ONLY")
        self.assertEqual(conn.calls[1:3], ["SET LOCAL statement_timeout = '2s'",
                                          "SET LOCAL lock_timeout = '1s'"])
        self.assertIn("FROM pg_roles", conn.calls[3])
        self.assertEqual(conn.rollbacks, 1)
        conn.close()
        self.reader._driver.role = ("hdvia_production_reader", True, False, False, False, False)
        with self.assertRaises(LedgerUnavailable):
            self.reader._connect()
        self.assertTrue(self.reader._driver.connections[-1].closed)


if __name__ == "__main__":
    unittest.main()
