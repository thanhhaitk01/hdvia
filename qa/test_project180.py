import os
import unittest
from unittest.mock import patch
from qa.project180 import cases, run, TRACKS, BUDGET, ROUNDS


class Curriculum(unittest.TestCase):
    def test_matrix(self):
        self.assertEqual(len(TRACKS)*40_000_000, BUDGET)
        self.assertEqual(len(list(cases(0))), 850)
        self.assertEqual(len({r[3] for k in range(ROUNDS) for r in cases(k)}), 15130)
        with self.assertRaises(ValueError):
            list(cases(ROUNDS))

    def test_stop(self):
        for signal in ("", "1", "false"):
            with patch.dict(os.environ, HDVIA_AUTOMATION_STOP=signal):
                with self.assertRaises(SystemExit):
                    run(0)
