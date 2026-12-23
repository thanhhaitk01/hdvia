import os
import unittest
from unittest.mock import patch

import learning_repair as lr


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.base = {f"lookup/{i}/{j}": j != 4 for i in range(2) for j in range(5)}
        self.base.update({"price/0": False, "intent/price/0": False, "control/0": "stable",
                          "live/hours/1": "verified"})
        self.good = {**self.base, "lookup/0/4": True}
        self.source = lr.ANCHOR + lr.INTRO

    def test_strict_gain(self):
        self.assertTrue(lr.improves(self.base, self.good))
        self.assertFalse(lr.improves(self.base, self.base))
        for key, value in (("lookup/1/1", False), ("control/0", "different"),
                           ("live/hours/1", "other")):
            self.assertFalse(lr.improves(self.base, {**self.good, key: value}))
            self.assertFalse(lr.improves(self.base, {k:v for k,v in self.good.items() if k != key}))

    def test_wrong_intent(self):
        changed = {**self.base, "price/0": True}
        self.assertFalse(lr.improves(self.base, changed))
        self.assertTrue(lr.improves(self.base, {**changed, "intent/price/0": True}))

    def test_stop(self):
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"), patch.object(lr, "measure") as m:
            self.assertEqual(lr.propose(self.source, b""), "")
            m.assert_not_called()
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0"), patch("os.path.lexists", return_value=True):
            self.assertFalse(lr.enabled())

    @patch.object(lr, "enabled", return_value=True)
    def test_unstable_replay(self, _):
        with patch.object(lr, "measure", side_effect=[self.base, self.good, self.good, self.base]):
            self.assertEqual(lr.propose(self.source, b""), "")

    @patch.object(lr, "enabled", return_value=True)
    def test_only_keep_improvements(self, _):
        with patch.object(lr, "measure", side_effect=[self.base, self.good, self.base, self.good]):
            diff = lr.propose(self.source, b"private input")
            self.assertIn("cho mình biết", diff)
            self.assertNotIn("service = ", diff)
            self.assertNotIn("private input", diff)
