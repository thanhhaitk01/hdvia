import os
import unittest
from unittest.mock import patch
import guide_cycle as cycle
import guide_practice as practice


class Practice(unittest.TestCase):
    def test_stop(self):
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
            self.assertFalse(any(cycle.health().values()))

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_recovery(self):
        with patch.object(practice, "trial", side_effect=RuntimeError):
            self.assertFalse(cycle.health()["probe"])
            self.assertEqual(cycle.recognize("So sánh Hà Nội và Huế")["purpose"], "COMPARE")
        self.assertTrue(cycle.health()["probe"])
        self.assertFalse(practice.accepted({"x":float("nan")}))
        self.assertFalse(practice.accepted({"x":1}))

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_national(self):
        self.assertEqual(cycle.exercise(0), (204, []))

    def test_recheck(self):
        _, eid = next(cycle.places())
        claim = dict(entity_id=eid, topic_id="overview")
        self.assertEqual(cycle.coverage([])["missing"], 170)
        self.assertEqual(cycle.coverage([claim, claim])["missing"], 169)
