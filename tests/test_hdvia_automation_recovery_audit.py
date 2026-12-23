import unittest
from unittest.mock import patch
from recovery_audit import compare, run


class Audit(unittest.TestCase):
    def test_transition_counts_and_privacy(self):
        keys = [("A", "HISTORY", f"private-{i}") for i in range(300)]
        old = {k:i%2 == 0 for i,k in enumerate(keys)}
        new = {k:i%4 < 2 for i,k in enumerate(keys)}
        report = compare(old, new)
        self.assertEqual(report["lost"], 75)
        self.assertEqual(report["gained"], 75)
        self.assertEqual(report["both_failed"], 75)
        self.assertNotIn("private-", str(report))
        self.assertFalse(report["release_authorized"])

    def test_incomparable(self):
        old = {("A","B",i):True for i in range(300)}
        with self.assertRaises(ValueError):
            compare(old, {})
        with self.assertRaises(ValueError):
            compare(old, {**old, ("A","B",0):1})

    def test_stop(self):
        with patch("recovery_audit.enabled", return_value=False), self.assertRaises(SystemExit):
            run([])
